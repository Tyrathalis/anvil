# M13 plan — WHAT IN THE RECIPE PRODUCES THE GAIN (OPENED 2026-11-18, ADR-0127)

**Doc status:** historical · M13 plan (opened 2026-11-18, ADR-0127; closed 2026-12-10, [ADR-0139](../decisions/ADR-0139-m13-closeout.md)): Builds 0 to 2 closed; Build 3 closed with the control, search off and the second control read (ADR-0135) and soft targets deferred; every open item is routed by name in ADR-0139; the record: m13-running-record.md

*Status: OPEN. Chartered 2026-11-18 ([ADR-0127](../decisions/ADR-0127-m13-charter.md)); the user agreed the order and pinned the seven forks the same day. Builds 0 to 2 are closed ([ADR-0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) to [ADR-0134](../decisions/ADR-0134-m13-build2-one-queue.md)); each build's section below carries its close. Build 3 is open ([ADR-0135](../decisions/ADR-0135-m13-build3-arms.md)): the control, search off and the second control are closed and the soft-target arm is not launched. The diagnostic reads of 12-06 corrected search off's verdict (it does not lose to the control), and its pre-spike average `m13-nosearch/avg-169-173` was promoted on 12-07 (ADR-0135, addendum 12-07; review: [neon-review-2026-12-05](../ops/neon-review-2026-12-05.md)). The session-by-session record is [m13-running-record.md](m13-running-record.md).*

## Charter

**M13 finds what in the recipe of record produces its gain, by training three arms from one checkpoint at equal box time and reading each head to head against the control.** The big run showed that training scale works (+9.46pp over its era reference, network alone). It did not show whether the search teaches, and its last segment did not improve the network. The milestone's product is a recipe of record with a measured reason for each part it keeps.

The deployable asset is still the network alone. The benchmark it is building toward is Commander precons, two-player first.

## The facts it starts from

- **Segment 5 failed to improve the network.** `iter-405` and `iter-513` are level head to head (0.5019 ± 0.0055), under a halved anchor draw. A control arm is expected to move little, so a real gain in another arm is easy to see.
- **The search's ranking carries signal where it does not act.** The un-acted slope is +0.351 ± 0.073 on 2,264 windows. The soft-target arm cleared its gate with no dose note.
- **Where the search acts, its preference was not realized.** The acted slope is −0.061 ± 0.110 on 163 windows, 1.9 standard errors from the 09-15 figure. It is a flag, not a finding. The search-off arm tests it.
- **The search costs 5.2 times the worker time of a game.** A search-off arm plays about 3.5 times the games at equal box time (*estimate*). With the search off, serving is the bottleneck (servers 89% busy).
- **Generation waits on its tails.** The big run's slots were idle 32% and 47% of its generation cells' wall time. Each iteration drained three cells.
- **The head-to-head read resolves 0.55pp at 5,000 games**, against 0.73pp through the heuristic. A week-long arm moved about 1.5pp at the big run's slope.
- **Four-player costs 13 times two-player**, and 15% of rollouts through the game copier fail on upstream master. The cause is not identified.
- **Upstream is 1,340 commits ahead.** Its heuristic has a Monte Carlo mode; the count-budget patch that makes it reproducible is built and unpushed ([m13-upstream-merge-scoping.md](m13-upstream-merge-scoping.md)).

## Build order

### Build 0 — the upstream merge and its reads

The merge is the opening boundary. It lands alone, as one commit after a tag, so that a changed number has one cause.

1. The merge, the forkcheck on the merged jar (for crashes and the copy-fidelity rate, not identity), and the count budget on the jar.
2. **The era bridge:** `iter-405` and `d6-run11/iter-019` against the plain heuristic, paired on the 11-07 confirm's seeds. This is M13's day-zero.
3. Monte Carlo on against off, heuristic seats only, and the count budget's calibration to an idle desktop.
4. `iter-405` against the Monte Carlo opponent. This read decides whether Monte Carlo becomes a training opponent (ADR-0126, 11-17 addendum).
5. **The held-out precon read:** `iter-405` on precon decks, two-player, with the share of unseen cards per deck on file. **Closed 11-19 ([ADR-0130](../decisions/ADR-0130-m13-held-out-precon-read.md)):** 0.4078 ± 0.0069 against the plain heuristic with unseen cards' text in the table, 0.2798 ± 0.0063 as served; the median deck is 80% unseen.
6. The copier's cause, on the merged engine. No four-player search or Monte Carlo read runs before it. **Closed 11-19 ([ADR-0131](../decisions/ADR-0131-m13-copier-cause.md)):** a player who has left the game; survivors still refer to that player's commander and effect cards. The two skips are routed to Build 1.

### Build 1 — the second fork commit: replay and the routed boundary items

One commit after the merge is proven. Each part is inert on the game path, so the commit is offered under ADR-0025's exemption and proven by trace hashes. A mismatch makes it a boundary.

- **Forced-decision replay** (the user, 11-18). A replay mode feeds a stored game's recorded answers back in place of a server. Its fidelity read: about 20 stored model-served games replayed, winners and final states compared with `games.jsonl`. If it holds, every stored window is reachable again: the gate on stored games, ADR-0125's truth stream on stored states, and crash reproduction.
- **The starting player in every game record.**
- **The next-boundary items of ADR-0126:** the `CensusRun -certify` and `PayDirective` deletion with the `payment-evalset-v2` re-certification, the NullPointerException crash, the oversize game's source, a heap flag for reads with deep rollouts.
- A crash fix never qualifies for the exemption. If the NullPointerException fix changes a game, it moves into the merge's boundary and Build 0's reads run after it.

**Built 11-20 ([ADR-0132](../decisions/ADR-0132-m13-build1-forced-decision-replay.md)), as two commits.** The inert one (fork branch `m13-build1`) holds the replay, the starting player, the deletion, the frame cap fix and a copy-leak guard, and matches the era's forkcheck baseline 500 of 500. The fidelity read is on file: 389 of 420 games replay identically, 26 more agree at every served decision, 5 differ. The re-certification retired `payment-evalset-v2` (25 of 280 windows reached). The fixes one (branch `m13-build1-fixes2`) holds two crash fixes, ADR-0131's skips and the fix for a leak the replay found: a search copy can put mana into the live game ([ADR-0133](../decisions/ADR-0133-m13-search-copies-leak.md)). It changes searched games; the user landed it 11-20 and the pin is `cf78d3f046`. The heap flag is `final_read.py --heap`. The token mapping failure is not fixed.

### Build 2 — throughput that changes no game

- **One queue per iteration** in place of three cells, in the loop. It leaves one drain per iteration where there were three.
- **One queue across seat arms** in `final_read.py` and the head-to-head read.
- **The learner's memory work and the loop config prune** (ADR-0126's next-boundary rows), since the loop is open anyway.
- A third server, tried with the search off, where serving binds.
- **The Monte Carlo share in the queue** (pin 7). Every iteration carries its 10%, as whole worker slices with the larger heap cap. Within an iteration those slices are queued early and interleaved, a few at a time, so their long games overlap the rest of the queue and no more than a quarter of the fleet holds one at once.

Proven by a paired cell: the same seeds through the old cells and the new queue give the same games.

**Built 11-20 ([ADR-0134](../decisions/ADR-0134-m13-build2-one-queue.md)).** The harness's `launch-group` runs several launches through one set of worker slots; the loop, its arm reads, `final_read.py` and `h2h_read.py` use it. The paired cell: 480 of 480 games identical. The Monte Carlo share is `--mc-frac 0.1`, two capped batches at the head of the queue. The store holds an iteration's mu and search rows as raw lines of its own games, and a 12-store window falls from 5,958 MB to 425 MB per loader process. A third server with the search off does not help (2,053 and 2,017 games an hour on two, 1,955 on three). The Monte Carlo leak guard is fork commit `68168fb214`, proven not a boundary; the user made it the pin 11-20. **Not built:** the loop config prune, which removes served parameters and so is a boundary; it goes to the recipe rewrite after the arms.

### Build 3 — the three arms

All three start from `iter-405` on the merged jar, run for equal box time under `--wall-hours`, and keep 480 games per iteration.

| Arm | What changes | What it answers |
|---|---|---|
| **Control** | Nothing: the recipe of record | The reference. Whether the recipe still improves the network on the new engine |
| **Search off** | No search in generation, so no acting by it and no labels from it | Whether the search teaches at all. It gets about 3.5 times the iterations and training steps |
| **Soft targets** | The search's ranking becomes a training target at windows where it does not act | Whether the ranking teaches more than the acted line does |

- **Order:** control, then search off, then soft targets. The control runs first because both reads need it.
- **The search-off arm confounds "no search" with "more updates"** (the user, 11-18: same game count first). If it wins, a follow-up arm holds the updates equal and gives each more games.
- **The reads.** Each arm's final checkpoint against the control's, head to head on 5,000 fresh-seed games. The read against the plain heuristic is the continuity number. The in-loop arm reads continue.
- **The soft-target arm's known risk** is ADR-0111: offline distillation toward the search lost up to 47pp with the dose. Its target weight is pinned from a short dose ladder before the arm launches.

#### At search off's close (written 2026-11-27)

The arm reaches 84 loop hours about 11-29 06:00. The launching session owns the close. Sources: the [audit review](../ops/audit-review-2026-11-27.md) and the audit session's follow-up notes (section 4 of its doc on branch `anvil-audit-fixes`, `cc0d7d1`), which this plan accepts.

**1. The arm's reads, on the tree and jar as they are.** Nothing merges before or during them, so search off is read with the instruments the control was read with.

- The promotion read: 5,000 games paired against `iter-405`, with the Monte Carlo and precon reads beside it (`scripts/m13_promo_read.sh`).
- The head-to-head against `m13-control/iter-064`: 20,000 games, bar 0.55pp.
- The battery's `analysis.md`, the run ledger row, the Now block.
- Check each read's `games.jsonl` for `yield_clock` rows. None are expected under `--quiet-box`; if any appear, score that read again after step 2.

**2. The merges, in the gap after the reads, with no loop or read importing the tree.**

**Landed 11-30** except the dated-comment sweep ([running record](m13-running-record.md), 11-30). The list below is as it was planned.

- `m13-tail-log` and `audit-land-now` into main. Both merge cleanly.
- `runs-launch-race` into main: the launcher reports a command that failed before its first state read at the launch line. GitHub's pytest job has failed on this since 11-25 and stays red until it lands. `anvil.runs` is imported by the live harness, so it waits with the others.
- Before the merge, one more commit on `audit-land-now`: `_game_stats` in `selfplay.py` leaves voided games out of `games` and of the non-decisive count, and reports them as `yield_voided`. Today a voided game inflates the non-decisive flag and lowers casts per game toward the casts-floor guard. It changes a guard's input only in an iteration that has voided games.
- Pyright, the configuration part only (the user, 11-27): leave the generated protobuf modules out and put `scripts/` on its path, then record the remaining count as a baseline and make the job fail only above it. The job reports 365 errors and is non-blocking; about 100 of them are configuration (*estimate from the log: 71 lines name the generated modules, 28 are scripts importing each other*). No runtime code changes.
- `loop-first-iter-gate` into main (the user, 11-28): the loop halts after the first iteration a launch completes if the generation server declined any ask or the mu tripwire counts more than 10. It replaces the sampled-serve smoke as a habit. **It halts any loop on the pinned jar with the Monte Carlo share on**, where the rollouts' fallbacks run near 33,000 an iteration; a loop that must run there before step 3's jar passes `--first-iter-gate off`. Before the second control's launch, its bar is confirmed by one iteration's counts on the new jar.
- `policy-cleanup` into main, last, after the close's own edits to CLAUDE.md: the standing-rules prune, the CLAUDE.md trim and the shorter style guide, a draft from another session with a review beside it ([policy-cleanup-review](../ops/policy-cleanup-review-2026-11-28.md), on the branch). Its adjustments are settled with the user before it merges. Its Now block is an 11-28 snapshot and is rewritten on the close's state.
- The dated-comment sweep (the user, 11-28), on its own branch, after the merges above: comments and `--help` text lose their dates, run names and iteration numbers in one pass. Its proof is that every touched file parses to the same syntax tree with docstrings set aside, so it is not a behavior change. `audit-arms` is rebased over it. If the gap is short it moves to the closing documentation pass. The style guide's "about 370" is not re-counted; the sweep's first step is the count.
- Riding on `m13-tail-log` (the user, 11-29; `eb9c0a9`): the loop's port wait, read-time yields off the loop clock, and the training gate's graphics rule. Their unit tests pass; one live loop iteration after the merge is their proof and the tail logging's.
- `scripts/h2h_read.py` (found at search off's close, 11-29): a relaunch after a pause replays from game 0 in new run directories, and a stop prints a traceback from the scoring step. It resumes into its earlier directories and exits cleanly on a stop. Not built.
- The suite, the lint gate, the push.

**3. The fork branch `audit-stage-a-split`, once the box is free.**

- The copier's crew and saddle lists map through `lenientMap`, not the strict map: a crew member that changed zones is found by id, and one that is gone is skipped without a "Couldn't map" line.
- Count what the copier leaves out (the user, 11-29). Every object a copy skips for want of a counterpart is counted by kind (a crew member, a remembered token, a departed player's card) and the counts are readable after `makeCopy`. This replaces the once-per-JVM print of the asking site as the instrument for the open token "Couldn't map" class: a Monte Carlo run then reports how often each kind occurs. The pattern is `NoCounterpartTally` in LordOfThePigs's copier rewrite ([comparison](discord-ai-plotting-survey.md), 11-29). It changes no game: it only counts.
- An original-untouched case in `CopierStateTest` (the user, 11-29): fingerprint the original game, copy it, play the copy forward through a payment and a rollback, and require the original's fingerprint unchanged. It tests the property the copy-leak guard enforces at run time. The model is his `GameCopierOriginalUntouchedTest`.
- Build. Run `McRolloutBridgeIsolationTest` and `CopierStateTest`, each alone (fork test classes are order-dependent).
- forkcheck, 500 heuristic games, pinned jar against the new one. Expected identical; any mismatch is a boundary.
- The 96 Monte Carlo games on the same seeds. Expected to differ: the isolation is a boundary for that opponent.
- The paired read of the Monte Carlo opponent against the plain heuristic, old jar and new, to size what the passing seat cost it. `iter-405`'s 0.5099 is re-read on the new jar.
- An ADR for the pin, a fork-lineage row, the state table.

**4. A second control on the corrected recipe runs next** (the user, 11-27; [ADR-0135](../decisions/ADR-0135-m13-build3-arms.md), addendum 11-27). Soft targets and its dose ladder follow it and are read against it.

- **What it is.** The recipe of record plus three corrections: the X mask, the two model corrections and the loss weighting (`audit-arms` commits 1, 5 and 7 of the eight, counted in branch order; the commit titled "Recipe change 7 of 7" is `--penalty 0`, the eighth, and is not in the arm), on the new jar from step 3. From `iter-405`, 84 loop hours, 480 games per iteration.
- **Its reads.** Head to head against `m13-control/iter-064` on 20,000 games, bar 0.55pp; the promotion read against `iter-405`. The Monte Carlo figures are read on the new jar on both sides.
- **Why before soft targets.** The control closed level with `iter-405`, so the recipe of record is not improving the network, and the audit found defects in the signal it trains on. A soft-target arm on that recipe would answer a question about a recipe that is about to change.
- **Its known cost is attribution.** It bundles three corrections and a jar. If it clears the bar, ablation arms on that one reference separate them. If it does not, the corrections stay in as corrections and the recipe question is unchanged.
- **Search off's reads are not affected.** They close against the first control.

**5. Before any arm from `audit-arms`.**

- `m13_arms.sh` takes each change as its own arm switch. Today commit 3 turns surface distillation on for the control and commit 8 sets the penalty for every arm.
- Optimizer state: the loop unlinks the previous accepted iteration's `opt_state.pt`, so an arm holds one file, not one per iteration.
- The ability table: `cand_abil_proj`, and the stack projections' text columns if separable, get a learning-rate group of their own (ADR-0069).
- Surface distillation, to know and log before its first arm: its gradient reaches the trunk as well as the surface heads; it samples sub-rows evenly across the replay stores, ignoring `--weights`.
- The capacity and optimizer changes (the ability table, surface distillation, optimizer state, the allocation detach) and `--penalty 0` are one arm each, after the second control.
- **The allocation detach (commit 6) answers the distilled-clone rule before it is an arm** (the user, 11-28). The rule says a head trained on search-adjudicated labels needs a representation trained on them ([ADR-0096](../decisions/ADR-0096-m10-closeout.md)); the detach removes that training, and commit 3 does the opposite for the surface heads.
  - **What the control's records already say** (65 iterations, read 11-28). The head's AUC is flat near 0.75. Tau is noisy from one iteration to the next (0.008 to 0.041) and its 16-iteration mean falls from 0.029 to 0.022. The searched share of windows rises from 0.36 to 0.40. The allocation term's gradient in the trunk is 3 to 10% of the policy gradient's.
  - **The read that decides it, with no box time beyond a fit:** fit the head on a frozen trunk at `m13-control/iter-064`, as ADR-0112 did, and compare its held-out AUC with the loop-trained head's on the same searched windows. Equal within noise: the trunk training buys the head nothing, and the detach is a simplification that can run as an arm. Lower: the rule holds here and commit 6 is dropped.
  - **If it runs,** its pre-registered reads add the head's AUC and the searched share at the pinned recall to the strength reads.
  - **Tau's noise is its own item.** The fit uses 4,000 windows with about 350 positives. A larger sample or a smoothed tau is routed to the loop config prune.
- For the second control itself: `audit-arms` is reordered or cherry-picked so commits 1, 5 and 7 stand without the others, and the X mask is smoke-tested on the new jar (a sampled server; an X spell cast with its X, a non-X cast recording no X).
- **Launched 11-30 22:24 as `m13-control2`** (ADR-0135, addendum of 22:24). Before it: ([running record](m13-running-record.md), 11-30 evening): the arm's branch is `m13-control2`; the switches, the single `opt_state.pt`, `--abil-lr` and the surface distillation line are on `audit-arms`; the smoke passes after one fix. The frozen-trunk fit is run and does not decide the detach. The entropy floor is 0.05 for every arm on the tree (the user, 11-30). The plain and precon references are re-read on the pin (0.5982 and 0.4092; ADR-0138, late addendum).
- **Closed 12-05** (ADR-0135, addendum of 12-05): level with the first control (`iter-063` scores 0.5040 ± 0.0027 head to head, 20,000 games), no promotion. The final iteration reads about 2pp under `iter-063`; three of four retrains of it do too, across subsample and shuffle seeds (record, 12-06); a guard that sees such an iteration is routed to the next arm's scoping.

**Unchanged:** every arm starts from `iter-405` unless a promotion moves the warm start (ADR-0135, addendum 11-22); the package pins hold until the last arm's close.

### Build 4 — the value-head track, beside the arms

[ADR-0125](../decisions/ADR-0125-value-head-track.md) in a worktree: the truth stream, the critic, the student. It opens with the recompute of the Build 1 holdout figure with ties averaged, since the guard floors are in the old unit. Its bars are pinned at its own scoping. It does not enter an arm.

### Proposal for the next scoping (2026-12-07; nothing here is decided)

Written for a scoping session in a fresh context. The evidence is in the [running record](m13-running-record.md) (12-05 to 12-07), [ADR-0135](../decisions/ADR-0135-m13-build3-arms.md) (the addenda of 12-05 and 12-07) and the two reviews ([12-05](../ops/neon-review-2026-12-05.md), [12-07](../ops/neon-review-2026-12-07.md)). The user's leaning (12-07): stop reading checkpoints and carry on; another nine box hours on the promoted checkpoint and earlier search-off windows would help less than the next arm. Both reviewers agree.

**What Build 3 established.**

- No arm moved off `iter-405`'s plateau. The first control, the second control's five-checkpoint average (−0.02 ± 0.69pp) and search off (in-loop reads flat over 178 iterations) all read level with it or within about 1.5 points, after 84 box hours each.
- Search shows no gain in these arms, at 1.20 hours an iteration against 0.44 for search off (Neon, from the loops' logs). Search off does not lose to the control.
- A final checkpoint is not a measurement of an arm: two closes were read on a checkpoint 2 to 4 points under its neighbours.
- Lookahead still lifts `iter-405` (+2.32 ± 0.55pp), and the second control's checkpoints with lookahead read level with their network alone. This is unexplained.

**What the signal measurements of 12-07 night add** ([running record](m13-running-record.md), the three entries of 12-07 night; [Neon's signal review](../ops/neon-signal-review-2026-12-07.md)). They change point 4 below and the questions under it; read them first.

- **An iteration's gradient has no detectable mean.** Ten probes at fixed checkpoints find the signal within about one standard error of zero. Two independent batches would agree at cosine 0.5 only above 3,200 trajectories in the trunk at the 2 standard error bound (12,900 by point estimate); an iteration has 720. Neon reaches the same verdict from the weights' path.
- **More games per update alone is unlikely to be enough.** A search-off arm at 1,300 games an iteration has an expected batch-to-batch cosine of at most 0.38 in the trunk. No such arm is proposed.
- **The value head's baseline is worth 2.7 times the games of no baseline** (trunk gradient noise on 1,440 on-policy trajectories at `iter-405`), at about 0.44 holdout Spearman. A better critic is therefore a direct route to signal.
- **Rollouts paired from the game's start are not the route.** Outcomes within a seed correlate at 0.46 ± 0.05 (self-play) and 0.53 ± 0.05 (heuristic), and a leave-one-out baseline cuts gradient noise 1.4 times, less than the value head already does.
- **The instrument.** `rl.py --grad-probe` (branch `grad-probe`, not merged) reads a baseline's gradient noise on stored games in about four minutes, with no game played. The 960 paired games at `iter-405` are stored (`data/trajectories/crn-s*`) as its fixed test set. `--noise-salt` on the server plays one seed several ways.
- **Two defects Neon names, checked in part, not yet acted on.** V-trace with `c_bar` 1 at a mean ratio of 0.984 passes little of the outcome to early windows on replay rows; the value head reads 3.4 points above the outcome in every iteration, which with clipped ratios pushes the policy away from the replay's. The sizes are not measured.
- **The user (12-07 night):** v2 waits until an update shows signal; the value head matters because advantage estimation is one of the few ways to draw more signal from a game this noisy.

**What the late review and discussion of 12-07 add** ([Neon's position review](../ops/neon-position-review-2026-12-07.md), with this session's checks; [running record](m13-running-record.md), 12-07 late). They qualify the block above and the ordered start below; nothing is decided.

- **The probe's `all` and `heads` rows are struck.** `assemble.sched_proj`, a zero tensor at learning rate 0, carries 99.7% of the mean gradient's squared norm (rechecked on the wide probe). The trunk rows stand. The probe is fixed before it merges: leave out parameters at learning rate 0, report the policy heads as their own group, and give the three baselines the same penalty.
- **The wide probe's bound does not transfer to an on-policy arm.** Seven eighths of its rows are stale, and per-trajectory trunk gradient energy on rows one to three iterations old is 0.36 to 0.16 of the fresh rows' (rechecked). On the on-policy paired games Neon's bound is looser: cosine 0.5 above 1,740 trajectories.
- **A better state-value baseline is worth a small factor.** Neon's CPU audit on 240 trajectories puts the three no-training candidates of step 2 at −4 to −9% (the full-visibility critic), under 0.5% (the bias removed) and 10 to 13% (pairing on top of the value head), and caps any state baseline near 1.4 to 1.6 times the present head. None of this is rechecked here.
- **The signal shrank; the noise did not grow** (this session, recomputed). Trunk cosines between consecutive 25-iteration steps of the big run are +0.164 and +0.142 at its start and average about +0.003 from iteration 350 to 500, with step norms between 1.40 and 1.68 throughout.
- **Candidate: train on pivotal decisions with outcome truth (the user and this session, 12-07 late; Neon lists it independently and ranks it last on cost).** Fork a state, force each candidate action, play each to the game's end, and train on the difference. Its truth is the outcome, not a critic's value, and its noise is only what follows the decision. *Estimate, not measured:* a 5-point difference between two actions needs about 60 paired rollouts for one standard error, and a 15-point difference a ninth of that, so the method depends on finding the large ones cheaply (the search's margin, the allocation head, swings in the value head).
  - **Its first measurement.** A few hundred windows where the search disagrees strongly with the policy, both actions played to the end. It tests the search as a teacher against unbiased truth and counts how often real advantages are large.
  - **What the fork already does (read in the code at the pin, 12-07 late; not run).** `-forcebranch` plays cast against pass from one fork point with paired seeds, K times each, to the game's end; `-forceseq <n>` holds either for n turns; `-forcechoice` forces an option index at tutor and pay-or-decline windows. All fork at a drilled turn's first-main priority window. Missing: forcing one named option against another at a priority window (which spell, which target), attacks and blocks, and a fork at an arbitrary stored window. The last is the replay's fork point, already routed to Build 4.
  - **The prior from M7 ([ADR-0052](../decisions/ADR-0052-ksizing-read-map-serving-mismatch.md), [ADR-0053](../decisions/ADR-0053-sequence-probe-resolution.md); August, a far weaker policy, an earlier era).** On 59 contested points a single cast-or-pass decision carried no resolvable difference (RMS true difference 0 at K = 16, bound about 0.08). Held over four turns it reached 0.085 to 0.090. So points drawn without a finder are not pivotal one decision at a time, and the unit may be a short plan. Those points were drawn by turn before a crash, not by the search's disagreement, and the contrast was cast against pass, not one option against another.
  - **12-08: the first read of it measured the wrong contrast, and a second is running** ([record](m13-running-record.md), 12-08; [Neon's audit](../ops/neon-audit-2026-12-08.md)). `-forcebranch` passes one window and then plays free, so 85% of its hold branches replayed the act branch's pick a phase later; the read was stopped. A pair mode now forces one of the policy's sampled non-land options against another (fork branch `fb-pair-outcomes`, instrument only), and `m13-fbpair` sizes the spread of their outcomes. Still missing: attacks and blocks, holding a card across turns, a finder, and server noise shared between branches.
- **Candidate: a distillation pilot from lookahead games (Neon, both reviews).** It tests whether the network can absorb what the search finds. The lookahead read saved no observations, so its games are regenerated (Neon: 16 to 18 box hours in all).
- **Candidate: a bootstrapped advantage from a new offline full-visibility critic (Neon's first and second ranks).** Its risk is the search's: it trusts a learned value at the next state. Measured 12-07 and 12-08 on `iter-405`'s own head: GAE cuts trunk gradient noise 13 times at λ 0.95 and 29 times at 0.8, and the mean it then shows grows with falling λ, which is the head's error by construction. Removing the head's mean error by phase and seat takes 23 to 31% off it, so the error is not an offset a table repairs. A critic for this use is gated on the mean's length staying flat in λ on the probe, before any arm.

**For the fresh session, in order (proposed).**

1. Merge or rebase `grad-probe` (the probe, its report script and tests, the salt flag), with the quickstart's lines for the new flags.
2. Probe the candidates that need no new training, each against the trainer's 0.0594 on the fixed test set: the full-visibility critic through the trainer's existing critic path (`d4-critic-fullvis` is from an earlier era and may not load on today's observations); the pairing as a control variate on top of the value head; the value head with the 3.4 point bias removed.
3. Set ADR-0125's layer 2 bar in the probe's unit: a critic clears it by a named factor of gradient-noise reduction on the fixed test set, before any arm.
4. Decide whether a mid-game fork is measured (it needs layer 1's fork machinery), and whether Neon's two defects get a probe each (replay rows under `c_bar` 1 against on-policy rows).

**Proposed, for the user to decide.**

1. **Arms keep starting from, and are read against, `big-run/iter-405`. The promotion of `m13-nosearch/avg-169-173` is withdrawn.** Its reads are kept as exploratory. Neither reviewer would warm-start or ship from it without a fresh-seed read first (a 10,000-game head to head against `iter-405` and a plain read, about 4.7 hours).
2. **Every arm's verdict is read on the weight average of its last five checkpoints, fixed in the arm's record before launch.** With it: `scripts/avg_ckpts.py` drops `alloc_fit` and compares the frozen card buffers by value; the gate is tested clustered by game index, the head to head's unit. The average absorbs a one-iteration drop and not a four-iteration spike, so a `kl_mu` guard sized on the corrected tree goes with it.
3. **Search off is the base recipe of the next arm.**
4. **The next arm is the value-head track ([ADR-0125](../decisions/ADR-0125-value-head-track.md)), not soft targets or another control.** Soft targets is deferred by name: it distills a search that these arms did not learn from. *After 12-07 night:* the track's goal is lower gradient noise, measured by the probe, and its critic is scored offline before an arm is spent on it.
5. **The fresh-against-replay reads of iteration 64 are dropped.** Three of four retrains fell whatever was drawn, and the averaging rule absorbs it.

**Not run, on purpose.** Fresh-seed reads of the promoted average; averages of search off's iterations 60 to 64 (the equal-updates checkpoint) and 125 to 129 (the quietest late window). What is lost: whether search off on the old tree broke the plateau or traded passivity for casting more, and its curve by iteration for sizing an arm's length.

**Before any launch (Neon; about 15 minutes, not rechecked here).** One search-off iteration replayed on the corrected tree with a sampled-serve smoke: dropping the search losses re-sizes the trunk's steps (ADR-0119), and there is no corrected-tree search-off telemetry to size the `kl_mu` guard or check the first-iteration gate.

**What the critic's results of 12-08 and 12-09 add** ([running record](m13-running-record.md), 12-08 evening to 12-09 09:17; [ADR-0125](../decisions/ADR-0125-value-head-track.md), the addendum of 12-08 and its results). They bear on point 4 above and on the bootstrapped-advantage candidate; nothing here is decided. Written for a scoping session in a fresh context.

- **A full-visibility critic exists and ranks better.** `m13-critic-2/best.pt` (15,000 steps from `iter-405`, 2% of each game's windows) reads +0.105 ± 0.024 over `iter-405`'s served head on the bank's 698 contested rows (0.426 against 0.321) and is calibrated (temperature 1.02 ± 0.04). The first run failed by fitting the games in its buffers at a high rate; the trainer and loader are repaired and about four times faster.
- **Raw, its values do not repair the bootstrapped gradient (bar 3 fails on its first term).** On the 1,440 on-policy trajectories the trunk's S still grows as λ falls: 2.6 ± 1.4 times from 0.97 to 0.9, and +6.8 standard errors from 0.9 to 0.8. Noise falls 22 times at λ = 0.9. The bar's third term could not have passed at this size and says nothing. All of the growth is in the cast-against-pass choice; the other 17 heads read zero at every λ.
- **Most of its failure is a table of offsets (run `m13-critic-oof`, 12-09; [Neon's review](../ops/neon-bars-review-2026-12-09.md), finding 6).** With each (phase, active player) cell's mean of value minus outcome subtracted, fitted out of fold, the critic's rise in S from λ = 0.97 to 0.8 falls 78%, to +3.7e-06 ± 2.1e-06 (t +1.7); the served head's falls 34% and stays at t +4.7. Noise at λ = 0.8 stays 34 times under λ = 1. Neon's stop rule still trips: the policy heads other than priority show no signal (at most 2.0 standard errors), and S(0.8) over S(0.97) is 2.3 ± 2.0 against 1.5. Whether that closes the route is this session's to decide: the signal is in the cast-against-pass choice alone, and nothing yet shows it is the outcome's gradient.
- **It is no better a luck ledger (bar 4).** The 953 games are four samplings of 240 seeds. Clustered by seed, the critic against the served head is +0.0125 ± 0.0139 in Ante's variance ratio (0.950 against 0.937) and the served head against the old critic is −0.0475 ± 0.0184 (0.985). Play-or-draw alone reads 0.988. The state table still names `d4-critic-fullvis` as the Ante critic. The ledger has a small standing fault: pooled draw nodes read a positive mean in 55 of 62 earlier reports (Neon); it cancels in signed game sums and its cause is not found.
- **Layer 3 is open by bar 1 and unscheduled.** A caution from the run: with the opponent's hand hidden the critic's contested read peaked at step 3,000 (0.374) and ended at 0.356, so later training leaned on information a masked student cannot see.
- **Left open by this session.**
  - `value_pretrain.value_logits`, the loop's anchor path, leaves out the stack rows (up to 0.42 logits on `iter-405`). Fixing it changes the recipe of record. Ante's evaluator is fixed (`3c63ed0`); earlier certifications are not re-read.
  - Branch `grad-probe` (`6a5cded`, `main` merged in) holds the probe and is local and unreviewed. The fork branch `fb-pair-outcomes` is local and unproven.
  - The bank is now a development set: six runs have been read on it.
  - `anvil.ante.certify` treats a store's games as independent and splits its β halves by index; on paired-seed stores both need clustering by seed.
  - `scripts/grad_probe_report.py`'s `heads` group is everything outside the trunk; it needs the policy heads split out.
  - About 67 GB of probe outputs, mostly bucket sums, under `data/runs/m13-gae-*` and `data/runs/m13-critic-bar3`, awaiting a keep-or-delete word.
- **Corrected 12-09 15:35 ([review](../ops/neon-scoping-review-2026-12-09.md)).** The two bullets above on the table of offsets do not stand: the offsets by phase were made by capped games, which the trainer scores 0 and the critic never trained on, and a table fitted on decisive games is flat. A critic trained on self-play alone shows the same growth. What stands is the raw verdict, and Neon's account of it: a one-step drop in value after a pass that returns within three windows.
- **Neon's order (judgment, not adopted).** Housekeeping; the 20-minute out-of-fold probe (now run); a lookahead-distillation pilot of 16 to 18 hours as the main bet (`iter-405` with lookahead reads +2.32 ± 0.55pp over the network alone); layer 3 low, and only if lookahead is to be reopened. It would not spend more on pivotal-decision forks or on Ante's 1.5 times bar.
- **Questions for the session.** Whether the shifted critic's result reopens a bootstrapped advantage (a self-play-only critic, or shifts fitted on earlier iterations), or the stop rule closes it; whether layer 3 is worth an arm given bars 3 and 4; whether the next signal route is the pivotal-decision candidate above, a different critic target (the on-policy value of one checkpoint, not a mixture), or neither; whether to withdraw or keep the `avg-169-173` promotion; which net is the Ante evaluator of record.

**The scoping session must also decide.**

- **ADR-0125's bars and its goal.** Its Layer 1 overhead bar assumed searched generation; on search off Neon puts one-in-four forks at K=4 near 25 to 30% of generation unless thinned (an extrapolation). The fork rate and K, the window, the holdout, the tie-averaged recompute of the Build 1 figure, and whether the goal is a policy gain, a reopened lookahead or Ante.
- **One arm or two.** Layer 1 on search off as one arm (loses clean attribution), or a 65-iteration search-off baseline on the corrected tree (about 29 hours, Neon's figure) while Layer 1 is built in its worktree.
- **Arm length:** 65 iterations (equal updates with the controls) or 84 hours.
- **A plateau stop rule:** what flat result ends reinforcement learning from `iter-405` in favour of the v2 boundary or pool growth.
- **Read hygiene:** the 11-07 seed set has carried eleven checkpoint reads against one draw of `iter-405`; rotate it or keep it.
- **Housekeeping:** the formal deferral of soft targets in ADR-0135; an arm record for `m13-nosearch`; whether the package pins hold through Build 4; the unattributed 3.3pp excess of `v0` over reward.

### After the arms

- **Straggler carry-over** (pin 3). With one queue, an iteration still drains once: about 15 of generation's 83 minutes per iteration in the big run (*estimate from the cells' idle totals*). Carry-over removes that, and it is what makes a cap raise safe. It changes which checkpoint finishes a game, so it gets its own paired comparison against the winning recipe. It is designed at the desk while the arms run.
- **The cap raise**, priced after carry-over.
- **The recipe of record is rewritten** from the arms' reads, and the pool grows by precon era on it.

## Pins (the user, 2026-11-18)

1. **Arm length:** a week each. The search-off arm's in-loop reads are watched for an early, clear separation.
2. **The arms' bar:** an arm differs from the control at 2 standard errors head to head on 5,000 games (1.1pp). An arm inside that band is reported as level, with the power statement beside it.
3. **Straggler carry-over runs after the arms.** Every arm goes without it, so the comparison is fair; each arm gives up about 15% of its games (*estimate*).
4. **The play-or-draw surface lands after the arms**, with the first pool-growth boundary, so the arms run on one engine.
5. **`Hard.ai` and `Hardest.ai` stay out of the arms' profile draw.** They are read once in Build 0 against the four current profiles.
6. **The benchmark's pins** *(set 11-19, [ADR-0130](../decisions/ADR-0130-m13-held-out-precon-read.md) addenda: 178 decks; three eras, 2011 to 2020, 2021 to 2023, 2024 to 2026, grown oldest-first; the rules, the tiers and the reference opponents pinned 12-10, [ADR-0140](../decisions/ADR-0140-precon-benchmark-pins.md))* (era boundaries, the rule set and bans per track, the reference opponents) are set when the held-out precon read is in.
7. **Monte Carlo is a training opponent at 10% of games, in every arm** (the user, 11-19, on Build 0's read 4; [ADR-0129](../decisions/ADR-0129-m13-monte-carlo-opponent.md), second addendum). The share comes out of the heuristic-seat games: about 50% self-play, 40% plain heuristic, 10% Monte Carlo at the 8-round count budget. Other ratios are an arm of their own after the three.
8. **The search-off arm keeps 480 games per iteration.** An equal-updates arm follows if it wins.
9. **Forced-decision replay is an M13 item** (Build 1).

## Done-when

1. The merge is landed and the era bridge is on file.
2. Forced-decision replay has its fidelity read on file, pass or fail.
3. The single queue runs in the loop and its paired cell matches.
4. Each of the three arms is read head to head against the control on its bar.
5. A recipe of record is named with the reason for each part, or the ADR says which parts the arms could not separate.
6. The held-out precon read and the copier's cause are on file.
7. The value-head track's first layer is read on its bar.
8. The closeout routes the deferred items by name.

## Kill conditions (pre-registered)

- **The era bridge.** `iter-405` reads more than 3pp below its paired old-jar figure against the plain heuristic. The arms do not start; the difference is attributed first (the heuristic's change against a broken hook).
- **An arm trips a run guard twice** on the same row. The arm stops and is read where it stands.
- **The control arm falls.** Its in-loop read drops more than 2 standard errors below day-zero at the mid-point. The recipe does not hold on the new engine; the arms pause and the value anchor's draw is read first.
- **The soft-target dose ladder loses at every dose.** The arm is not run, with the ladder as the reason.

## Inherited obligations and hazards

- Power statement before every launch. Arms are sized against the read's resolution before they are ordered.
- Numbers are not compared across the merge. The era bridge is the only link.
- A fixed truth set is memorized inside a run and goes stale as the policy moves (ADR-0124).
- No tree edits while an arm runs; desk work is in worktrees.
- Calibrated timings launch with `--quiet-box`.
- The upstream stream is unchanged: one engine PR and one GUI PR at a time, from `../forge-upstream`.

## Out of scope / routed by name

| Item | Disposition |
|---|---|
| The opponent mix (for example 60 / 30 / 10 against the arms' 50 / 40 / 10) | After the arms, as its own arm against the winning recipe: the search decision changes what each kind of game costs |
| More learning per game | Folded into the search-off arm and its follow-up; a separate arm only if those leave it open |
| The engine benchmark and port | Deferred behind the search-off read: search off (about 5 times) and the queue are cheaper throughput |
| The short format, the Pauper testbed, a second format | Deferred: the benchmark is precons |
| The belief sampler, ponder-time search | After the arms' decision on search |
| A hidden-card prediction target (the opponent's deck contents from the commander and the cards seen, labelled by full-visibility states) | With Tutor: it shares the deck representation. Raised 11-18; read as intermediate data whether or not it moves the winrate. Distinct from the belief sampler above, which it could later feed |
| The same target for the model's own deck (the user, 11-20): predict its own library's contents from the cards seen. It covers a card exiled face-down at random, and playing a deck whose list the model was not given | With the hidden-card target above: one head, both players. Whether the own-deck list is withheld from the observation is a separate surface decision, made there |
| The four-player track | After the copier's cause and the two-player held-out read; a held-out pod read before any pod training. It opens by re-measuring the rollout failure rate with ADR-0131's skips in the pin (not yet run) |
| Pool growth by precon era, the trunk-capacity probe | After the recipe is rewritten; the probe before any capacity change |
| Learnable stops | Re-deferred: a new surface, after the arms |
| The generic target choosers, the untraced callbacks, the late-payability scan | With the play-or-draw boundary |
| Shipping the network | The user's call on timing; independent of this order |
| The infrastructure survey's remaining findings (ADR-0126, first addendum; the list is in ADR-0134, section 7) | The documentation pass that closes M13. Build 2 built the stop verb, the generation memory hold and the port check |
| The loop config prune (the plan and schedule heads' parameters in the checkpoint) | With the recipe rewrite after the arms: it changes what is served (ADR-0134) |
| The replay's fork point (stop at a tape entry, then the existing copy runners) | With its first consumer, Build 4's truth stream. It reads the copier's skip counts and relies on the original-untouched test, both built in the close's fork step |
| The record of a one-candidate `chooseSingleStaticAbility` ask (the oversize game's size) | With the play-or-draw boundary: it changes the history the server is shown |
| The single-occurrence crashes (`getDividedValue`, `AttachAi.affectsAttached`, `checkRemoveCounterCost`, the `StackOverflowError`), the copier's mana copy, the `OptionalDecider` ordering, the `SacrificeEffect` index, the charm null check | The upstream worklist, as candidates |
| A Monte Carlo opponent whose rollouts play a network in the model's seat, as a training-only opponent beside the fixed one (the user, 11-30). The network is the checkpoint of record, not the checkpoint in training: the opponent is the same for every arm and changes only at a promotion, which is already a comparison boundary | After the arms, as a recipe question measured like an arm. First step: how the rollout's copy treats the model seat's hidden hand. Open costs: the server asks inside each rollout, and replay from seeds once a server answers there |
| How often a served game differs from itself (the user, 11-30). The same few hundred network-alone games are played twice on one jar and one server setup, and the games that differ are counted; then the same with search. A server's answer depends on what else is in its batch, so a near-tie can flip. It already costs dropped records on a re-issued game, crash reproduction and the strength of seed pairing | In a gap between arms, under an hour of box time. If the rate is material: a serving mode for reads and replays whose answer does not depend on the batch (a fixed shape, mixed precision off), measured for its throughput cost. It also removes the replay objection to the Monte Carlo opponent above |
| A retried first iteration keeps the failed attempt's `mu.jsonl.counts.json` and can trip the gate on it ([Neon's review](../ops/neon-review-2026-11-30.md), 9.3) | Fixed 11-30 on `m13-control2` (`6c02e13`) |
| The promotion gate's pairing drops drawn and crashed games; `arms_report.py` counts both as losses; the head to head counts a draw as a half ([Neon's review](../ops/neon-review-2026-11-30.md), 5) | Decided 11-30 ([ADR-0135](../decisions/ADR-0135-m13-build3-arms.md), late addendum): a rules draw is a half, a cap against a fixed opponent is not a win, crashes are void. Built 11-30 on `m13-control2` (`6c02e13`) |
| The dose ladder's selection rule ([Neon's review](../ops/neon-review-2026-11-30.md), 4) | Decided 11-30 (ADR-0135, late addendum): the ladder screens at a dose named in advance (0.05), read head to head. The envelope's numbers are pinned before it launches |
| One training seed an arm: a head-to-head bar measures two checkpoints, not two recipes ([Neon's review](../ops/neon-review-2026-11-30.md), 4) | The soft arm's scoping: a second seed for any arm that lands within about 1.5pp |
| The trainer writes `opt_state.pt` every 200 steps under `--no-opt-state`; a restored optimizer's first step on the GPU is untested ([Neon's review](../ops/neon-review-2026-11-30.md), 3) | Before any `+optstate` arm |
| The allocation detach: a learning-rate group for the head, and the frozen-trunk fit on `m13-nosearch/iter-177`'s trunk, which had no allocation gradient ([Neon's review](../ops/neon-review-2026-11-30.md), 7) | Before the detach is an arm or is dropped |
| Surface distillation: no loop smoke, and its caches load once a store ([Neon's review](../ops/neon-review-2026-11-30.md), 8) | Before any `+surf` arm |
| `tuck_filled` never counts; errors on the value and allocation asks are not in `model_errors`; the gradient-norm rows' scale across terms; the mode probe's partial restore ([Neon's review](../ops/neon-review-2026-11-30.md), 9.1, 9.2, 9.4, 9.5) | The loop config prune and the next fork boundary; none changes a game |
| Neon's five open questions: V-trace ratios under the X mask, the entropy floor by segment, whether the step-size budget explains the flat control, the leaf horizon under soft targets, non-mana X costs ([Neon's review](../ops/neon-review-2026-11-30.md), "Blind spots") | The next scoping session, unverified. The first two can be read from the second control's own metrics |
| A preference for shorter games or less compute in the reward (the user, 11-30) | Not now: the cap already costs the win in training and in the gate. After carry-over and the cap raise, with the cap-draw census; if stalling remains, a win-only length term, never a per-action penalty |
| Retrain from a fresh network of the present architecture, with the checkpoint of record as the imitation source, then the modern recipe (the user, 11-30). It would give a ladder of comparable checkpoints at several strengths, on one architecture, jar and recipe, where an effect is large enough to read in days; a dose or recipe question could then be asked at each strength. The audit's document does not propose this in words: it proposes one v2 architecture and observation boundary (its Tier 2), which forces a retrain | After the arms (the user, 11-30), with the audit's Tier 2 as one v2 boundary: the goal is a clean staircase of comparable checkpoints. The idea came from the audit session's conversation and was not written down before this row. Open in its design: the imitation sources. A mixture is wanted, since `iter-405`, the heuristic and the Monte Carlo heuristic (level with `iter-405` at 0.4980) are strong in different places; how the sources are combined where they disagree is the question. One answer to weigh (the user, 11-30): a source marker in the input during imitation, one value per teacher, so each strategy is learned whole; a relative of the deferred skill token and the natural input for human-like play later. A patched heuristic would take a new value. To settle first: the marker labels whose play is imitated, never the engine's version, or it breaks the invariant that the model does not see the version. A pilot prices it: distill a fresh network from games on the pin and read how close it gets, and how fast |
| The deeper documentation pass (the user, 12-05): facts as records under `docs/data/`, generated views, a close script that evaluates an arm's pre-registered rules, open items as one registry, how ADRs are amended ([brainstorm](../ops/docs-brainstorm-2026-12-05.md)) | Its own session, on the user's word. Built 12-05: the arm and read records and the close script (`docs/data/`, `scripts/arm_close_report.py`); the status archive is frozen. Left: the open-items registry, the state of record as data, a generated project map, the recipe dump, the ADR amendment rule, the standing-rules prune |
| The value architecture for v2: a full-visibility critic with its own tower, a student value head, and an action-value head the policy acts on (the user, 12-09) | The v2 boundary's scoping. The considerations are in the [sketch](v2-value-architecture-sketch.md): the critic's consistency term and opponent input, the exploit-feedback loop through the pair fork, and scoring many-candidate decisions one pick at a time. Its pre-v2 measurements are `m13-critic-sp` and an offline student read on fresh rollout truth |
| A Spellbench entry, an LLM opponent seat, the learned ability encoding, learned dynamics, the skill token, match play, Tutor and Mentor, Trackio | Re-deferred with ADR-0126's reasons |
