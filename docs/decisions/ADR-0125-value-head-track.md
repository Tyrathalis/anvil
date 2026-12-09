# ADR-0125: The value-head track — rollout truth as a stream, the full-vis critic trained on it, the real-vis head distilled from the critic; the fixed bank retired; after the big run

- **Date:** 2026-10-29
- **Status:** proposed (the user's design call, 10-29 evening; deferred by name to the big run's closeout scoping — nothing here changes the recipe of record or the running loop; built as a worktree track with its own reads)
- **Design-doc anchor:** §3e (the value head under the loop), §4 (the asymmetric full-vis critic), §7 (the value function audited against rollouts; the Ante critic), §6 (Grindstone's drill provenance); supersedes [ADR-0124](ADR-0124-anchor-bank-refresh.md) §2–3 (the fixed segment-3 bank and the offline refit), keeps its §4–5; amends [ADR-0119](ADR-0119-value-function-first-before-the-big-run.md) item 4 (the amortized advantage head folds in)

## Context

The big run's value head slid from 0.48 to 0.33 holdout Spearman over 300 iterations while its anchor learned the
8,403-row Build 1 bank by heart ([ADR-0124](ADR-0124-anchor-bank-refresh.md): all-rows ρ 0.84 at `iter-301`). The two
boundary reads that followed said the leaf's ranking is not what caps strength at the 1pp level (rolls 4 −1.23 ± 0.83pp;
the recovery head transplanted +0.82 ± 1.20pp with-lookahead). The labeler re-price put ADR-0124's 40,000-state bank at
≈ 2.5–3.5 box-days (≈ 650 labels per box-hour at K=8 on `iter-301`; 133 worker-seconds per label). V-trace alone lands
near 0.25 on the bank (the 10-04 no-anchor control). The Ante ledger is critic-bound: `d4-critic-fullvis` corr(raw,
ledger) 0.163 and the head itself on omniscient windows 0.197 against a 1.5× bar that needs ≈ 0.58 (the 10-03 re-measure).

**The diagnosis, in one line:** every source of value truth the loop has is either noisy (one outcome per state) or fixed
(a bank), and a fixed bank fails twice — it is memorized within a run and it goes stale as the policy's states move. Both
failures come from the same property. The 10-25 design thread (the running record) already named the structural fix: a
full-vis teacher scored on real games, a real-vis student that regresses onto it after games complete, no randomized
hidden cards. What it lacked was the truth to train and audit the teacher with. **The fork's rollout labeler is that
truth, and it runs on the policy's own states if generation forks its own games.** A fork copies the whole game,
libraries included, so K rollouts from one state share the actual hidden information: their mean is a Monte-Carlo
estimate of the *full-vis* value at that state. The Build 1 bank has always been full-vis truth; a real-vis head
regressing onto it across many states integrates over the hidden-state posterior — the thread's own argument for the
teacher. So the stream and the teacher are one design at two prices: the Monte-Carlo teacher (unbiased, sparse,
expensive) and the learned teacher (dense, cheap, only as good as its calibration).

The pieces exist: the harness's rollout mode (`-rollout K`, `-points M`; turn-stratified fork points; a fork block of
K=8 to the games' ends p50 152 s; fidelity 451 clean / 48 divergence / 1 mismatch per 500 — divergence is label noise
here, not a defect), the bank format and the anchor loader (`bank-state.pt`; `ValueAnchor`), `--anchor-every` and the
memorization meter (ADR-0124 §4), the full-vis window (`featurize --full-vis`, `transform.full_vis`) and the critic
trainer (`finetune_value --full-vis --trainable all`; the loop's per-iteration critic phase, off in the big run).

## Decision

Three layers, built and read in this order, each with a bar before the next starts. Numbers that set bars are fixed at
the track's scoping session, not here; the shapes are.

1. **The truth stream (layer 1 — generation forks its own games).** At a registered fraction of generation games (the
   pre-registered starting point: one in four), one turn-stratified window is forked and K real-vis rollouts are played
   to the end by the serving policy (sampled, so the label is the behavior policy's value; the rollout policy and K are
   recorded per row). Each row carries the state, the K outcomes, and provenance (store, game, window, fork commit,
   checkpoint, era). **The anchor draws from a rolling window of the last W iterations' rows** (ADR-0124 §4's budget
   applies; with a stream the gap meter should read ≈ 0, which becomes its own check), **and a frozen slice per
   segment is the evaluation holdout** — re-based per era, never shared with training. Cost at the starting point:
   ≈ 19 worker-seconds per rollout, so K=4 adds ≈ 76 s per labelled game, ≈ 9% of an iteration's generation for 120
   rows an iteration and ≈ 12,000 a segment (the whole Build 1 bank every nine iterations). Label noise at K=4 is sd
   0.25 per row; the RankNet gate on |Δwr| re-bases to it. **Bars:** (a) the generation forkcheck — a mainline played
   with forks on must trace-hash identical to the same seeds without (the fork's server traffic and RNG get their own
   key space; `noise_seed(game_seed, s)` keys on the decision sequence, so the fork's draws must not advance the
   mainline's), (b) the generation cost at the registered rate ≤ +10% of the loop's iteration wall, (c) the meter's
   gap on the rolling window ≈ 0 while the holdout Spearman on fresh truth holds or rises over a segment-length cell.
2. **The critic (layer 2 — the full-vis teacher trained on the stream).** A critic tower with its own capacity (never
   serves; its policy heads are off-distribution by construction, as `d4-critic-fullvis`'s are) reads the full-vis
   window AND the acting seat's observation (the asymmetric-critic conditioning the 10-25 thread flagged) and trains
   offline on every store of the era: the rollout mean where a row exists (low-variance, full-vis truth), the game
   outcome everywhere (dense, noisy), recency-weighted across policy iterations and blind to the engine version
   (invariant 7). **Bars:** Spearman on the stream's frozen holdout against the serving head's and `d4-critic-fullvis`'s
   on the same rows by a registered margin; corr(raw, ledger) on the Ante arms — the ADR-0119 1.5× bar (≈ 0.58) is the
   long target, the first bar is a registered gain over 0.197.
3. **The student (layer 3 — the real-vis head regresses onto the critic).** After games complete, the value head trains
   on the critic's scores at every recorded window (dense targets; no mid-game leak by construction), replacing or
   mixing with V-trace's outcome targets as a paired arm decides; the trunk stays the policy gradient's (stop-grad, the
   rung-2 recipe). **The stream stays the audit (invariant 4):** the head's per-iteration Spearman on fresh rollout
   truth, the ADR-0124 meter and pause line unchanged. **Bars:** the student's holdout Spearman on fresh truth above the
   teacher-free head's by a registered margin; network-alone identical by construction (the head does not act), the
   with-lookahead paired read within its flag; then **the search-budget re-read** (rolls 2 → 4 and the deeper leaf
   modes) on the new leaf — the door a better leaf reopens, closed since the 10-29 rolls-4 read.

**Exclusions carried from the 10-25 thread:** the full-vis object evaluates states and supplies baselines; it never
chooses an action in a trajectory the policy learns from (rollouts are real-vis play; distilling an argmax over rollout
Q is the existing search's shape and allowed). No randomized hidden cards anywhere: the real game's hidden state is one
draw from the true posterior and carries the opponents' tells. Belief sampling stays the search's problem, separable.

## Consequences

- **ADR-0124 §2–3 are RETIRED unbuilt** (the fixed 40,000-state bank and the offline refit on it): three box-days for a
  snapshot that is memorizable and stale within the run, capped at ≈ 0.75 by K=8 label noise, when the stream delivers
  the same truth continuously. **§4–5 stand** and serve the big run's remaining segments in *hold mode*: the recovery
  head transplanted onto the running checkpoint (the user leans to it; +0.82 ± 1.20pp with-lookahead, network-alone
  identical), `--anchor-every` sized to ≤ 0.25 pass of the Build 1 bank, the meter and the pause line on; the
  pre-registered expectation is a Spearman that holds near 0.41, not one that rises — a drift toward 0.35 with the gap
  near zero means the draw budget's hold is too weak (the next arm is the frequency / weight trade at the same pass
  budget, a different question from memorization). The ADR-0123 floor and the ADR-0118 line stay on the old holdout
  until the stream's holdout exists.
- **The big run's remaining segments are not where value-head growth happens** — the transplant read put a better leaf's
  worth under 1pp at the precision we can afford, and the segments are policy-gradient-driven. The track opens at the
  run's closeout scoping (the candidate center of the next milestone, as the 10-25 thread proposed), or at a segment
  boundary only if layer 1 turns out cheap enough to build and forkcheck beside the run.
- **ADR-0119 item 4 (the amortized advantage head) folds into layer 3** (the critic's scores as the baseline); the Ante
  1.5× bar becomes layer 2's long bar. Grindstone gains a free instrument: rows with high rollout variance are the
  decision-sensitive states, provenance-traced to a real game by construction.
- **Routed by name to the scoping session:** the generation fork's determinism design (its own noise-key space; quiet
  with respect to the mainline's mu bookkeeping and the server's step counts); the fork-fidelity residual read as label
  noise (48 / 500 divergence); the critic's observation conditioning; the recency weighting across eras; the rolling
  window's W and the per-segment holdout's size; the teacher-versus-V-trace mixing arm; the rollout policy (sampled vs
  argmax) as a recorded choice with one paired read.
- No standing rule yet: nothing here is measured. The rule candidate ("value truth is a stream the loop generates, never
  a fixed set") is written when layer 1 clears its bars.

## Addendum 2026-12-08: layer 2 opens offline, before layer 1; its bars

The user's word of 12-08, after the fifth Neon review ([filed](../ops/neon-direction-review-2026-12-08.md)): the critic is trained first, offline, on game outcomes already on disk. Layer 1 (the truth stream) is not built; rollout truth enters as the judge, not as a training target. Layer 3 (the student) stays gated on bar 1 below.

**The run (`m13-critic`).** `finetune_value --full-vis --trainable value_path` from `big-run/iter-405`, on the model seats' windows of every store of `m13-control`, `m13-control2` and `m13-nosearch` (about 148,000 games; one in twenty held for validation), 10% of each game's windows per pass, 40,000 steps at batch 256, learning rate 5e-5. The checkpoint judged is `best.pt`, chosen on the validation games' loss and never on a bank.

**What it is a value of.** The win probability of the model's seat, with the opponent's hand visible, under the mixture of policies and opponents those three arms played: searched and search-off checkpoints near `iter-405`'s strength, in self-play and against the heuristic and Monte-Carlo opponents. It is not the value of one policy. Bar 3 is what tests whether that is close enough for a bootstrapped advantage on search-off self-play.

**Bars, registered before the run.** Spearman is against the rollout winrate on `data/runs/run-holdout-seg4-fv` (the critic) and `run-holdout-seg4` (the reference, `iter-405`'s served head), with ties at their average rank and a bootstrap over games (`scripts/critic_read.py`). In that unit the reference reads 0.778 ± 0.015 on the holdout (1,894 rows, 500 games) and 0.321 ± 0.039 on the contested rows (698 rows, 331 games).

1. **Ranking against truth (gates layer 3).** On the contested rows the critic's margin over the reference is at least +0.07 and at least 2 standard errors of the paired margin. On the holdout its margin is not under −0.01. An absolute 0.50 on the contested rows is the stretch target, not the gate.
2. **No memorization.** On the validation games `best.pt` reads a lower loss and an AUC no lower than the starting net's on the same windows.
3. **Gradient direction (gates any use of the critic's values in training; not required for layer 3).** The gradient probe on the 1,440 on-policy trajectories at `iter-405` with the critic's values in a bootstrapped advantage: the trunk's S at λ = 0.9 is at most 1.5 times its S at λ = 0.97 (the served head read 2.9 times); the noise per trajectory at λ = 0.9 is at least 10 times under λ = 1; the cross-check against the λ = 1 mean is positive at 2.5 standard errors or more.
4. **Reported, not gating:** the same margins on the bank's self-play rows alone; the Ante read (`anvil.ante.certify`) beside the old critic and `iter-405`'s head on one current-pin store; the value-minus-outcome offset by phase.

A failed bar 1 closes this critic and routes to the scoping session. Nothing here changes the recipe of record or the checkpoint of record.

**Result, 12-08 18:57 (`m13-critic`).** Bar 1 is missed: the contested margin is +0.0550 ± 0.0284 (1.94 standard errors) against +0.07 and 2; the holdout margin is +0.0173 ± 0.0080. Bar 2 is missed: validation loss 0.4024 against 0.4025, AUC 0.8937 against 0.8952. Layer 3 stays closed. The run fitted the games in its shuffle buffers at too high a learning rate and recovered only as the rate decayed ([diagnosis](../ops/neon-critic-diagnosis-2026-12-08.md); [record](../design/m13-running-record.md), 12-08 18:57). Bars 3 and 4 are not run.

**The second critic run, registered 12-08 before its launch (`m13-critic-2`).** The bars are the four above, unchanged, read on `best.pt` as chosen by validation loss. The definition changes on the evidence of three short arms and two reviews ([diagnosis](../ops/neon-critic-diagnosis-2026-12-08.md), [arms review](../ops/neon-arms-review-2026-12-08.md)): 2% of each game's windows and a 16,384-window buffer per worker, kept full across passes; 2.5e-5 with 1,000 warmup steps and cosine decay to zero over 15,000 steps (about 3.1 passes over the 140,304 games); 2,000 validation games at 6% of their windows; evals every 1,000 steps. Stores, seats, the trainable value path, the bank and the reference are as in `m13-critic`. Bar 2's start and best are both read on the new validation set. Reported beside the bars and not gating: the masked bank read (`run-holdout-seg4`) and the self-play contested margin. The reviewer proposed a calibration gate and a self-play floor as additions to the bars; neither is adopted here, since a change to a gate is the user's. The bank has now been read by four runs' in-run evals; a further sweep after this run treats it as a development set.

**A calibration gate is added to bar 2, 12-08, on the user's word, before `m13-critic-2`'s result.** Bar 1 is a rank correlation and cannot see a critic whose probabilities are too extreme; both of the critic's uses (a bootstrapped advantage, Ante's ledger) read differences in its probabilities. Bar 2 now also requires that `best.pt`'s optimal temperature on the run's validation windows lies in [0.85, 1.15]. The temperature is the single scalar T that minimizes the validation cross-entropy of sigmoid(logit / T); above 1 is overconfident. `m13-critic` read 1.57 at step 26,000 and the two 2% arms 0.94 and 0.97, on a 150-game sample, by the reviewer. The self-play contested margin stays reported and not gating: 369 rows give it a standard error near 0.035, and bar 3 tests self-play directly.

**Result, 12-09 00:00 (`m13-critic-2`): bars 1 and 2 pass.** `best.pt` is step 15,000. Bar 1: the contested margin over `iter-405`'s served head is +0.1046 ± 0.0237 (4.4 standard errors; 0.4255 against 0.3209), against +0.07 and 2; the holdout margin is +0.0374 ± 0.0073. The stretch of 0.50 is not met. Bar 2: validation loss 0.4037 against 0.4272 at the start and AUC 0.8947 against 0.8817, on 1,974 games; the temperature is 1.024 ± 0.040, inside [0.85, 1.15] (the start reads 1.126 ± 0.042 on the same windows). Bar 1's pass opens layer 3 to scheduling. Bars 3 and 4 are not run; bar 3 still gates training use. Reported, not gating: the self-play contested margin is +0.1183 ± 0.0362; the masked read of the same checkpoint is 0.3562 on the contested rows against 0.3209 (in-run, unpaired). [Record](../design/m13-running-record.md), 12-09 00:00.

**Result, 12-09 08:35 (`m13-critic-bar3`): bar 3 fails.** The probe ran under `m13-critic-2/best.pt` after a window-parity smoke. The trunk's S at λ = 0.9 is 2.6 times its S at λ = 0.97, against 1.5 (fail; the served head read 2.9). The noise at λ = 0.9 is 22 times under λ = 1, against 10 (pass). The cross-check against the λ = 1 mean is positive at 1.8 standard errors, against 2.5 (fail; 2.0 against the served head's λ = 1 mean). The critic's values stay out of training advantages. Layer 3 is not gated by this bar. Bar 4 is not run. [Record](../design/m13-running-record.md), 12-09 08:35.

**Result, 12-09 09:17 (`m13-critic-ante`): bar 4, reported.** `ValueEvaluator.example` first gained the stack rows it had left out. On 953 games of `iter-405` on the current pin, the corrected winrate's variance over the raw one's, at a fitted β, is 0.950 [0.926, 0.973] under `m13-critic-2`, 0.937 [0.913, 0.962] under `iter-405`'s served head and 0.985 [0.972, 0.998] under `d4-critic-fullvis` (90% intervals). The critic is no better an Ante evaluator than the served head. Its value minus the outcome on the on-policy trajectories is +0.016, against +0.011 for the served head. [Record](../design/m13-running-record.md), 12-09 09:17.

**Review, 12-09 10:18 ([Neon](../ops/neon-bars-review-2026-12-09.md)).** Bar 3's third term was mis-sized: a critic with no bias would expect about 1.1 standard errors on 1,440 trajectories, so the term is read as not informative and bar 3 fails on its first term alone. A CPU test suggests the critic's failure is a table of offsets by phase and seat; the probe with out-of-fold shifts is not run and is routed to the scoping session. Bar 4's games are four samplings of 240 seeds; clustered by seed the critic against the served head is +0.0125 ± 0.0139 in the fitted-β ratio. [Record](../design/m13-running-record.md), 12-09 10:18.

**Follow-up, 12-09 10:59 (`m13-critic-oof`; exploratory, no bar).** With out-of-fold shifts by phase and seat, the critic's rise in the trunk's S from λ = 0.97 to 0.8 falls 78% and is no longer resolved (t +1.7); the served head's falls 34% and stays at t +4.7. The policy heads other than priority show no signal under either. Bar 3's verdict on the raw values stands; whether shifted or self-play-only critic values may enter training is routed to the scoping session. [Record](../design/m13-running-record.md), 12-09 10:59.


**Decision, 12-09 13:50 (the user's word at the scoping session): `d4-critic-fullvis` is retired as the Ante evaluator.** The evaluator of record is `big-run/iter-405`'s served value head, read masked. On the 953 games of bar 4 the old critic's variance ratio is 0.985 against 0.988 for play-or-draw alone; the served head's is 0.937, better by 0.0475 ± 0.0184 clustered by seed. `m13-critic-2` is level with the served head (+0.0125 ± 0.0139) and is not adopted. The old checkpoint stays on disk until the next stale-data pass, since earlier certifications and five scripts name it. The promotion of `m13-nosearch/avg-169-173` is left as it stands: the user holds that it does not matter while the recipe is open, and arms are still read against `iter-405`.
