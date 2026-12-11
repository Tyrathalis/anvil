# ADR-0135: M13 Build 3 — the three arms' launch settings, the pre-registered reads, and the soft-target term

- **Date:** 2026-11-20
- **Status:** accepted (section 6 and the open items' recommendations by the user, 11-20; see the addendum)
- **Design-doc anchor:** [m13-plan.md](../design/m13-plan.md), Build 3 and pins 1, 2, 7 and 8; anvil-design-v2 §3e (search as the behavior policy), §6 (the loop); [ADR-0127](ADR-0127-m13-charter.md); [ADR-0134](ADR-0134-m13-build2-one-queue.md)

## Context

The plan pins what the three arms are, their length, their game count and their bar. It leaves the launch settings to this build: the flag strings, the seeds and ports, how the reads are run, and what the soft-target arm trains on. Two of the arms needed nothing built. The soft-target arm needed a training term that did not exist.

## Decision

### 1. One script holds the three arms

**`scripts/m13_arms.sh <arm> <hours>` is the arms' one definition.** It runs one self-play loop from `big-run/iter-405` on the pinned jar (`data/runs/m13-build2/forge-b2-mcguard.jar`, fork `68168fb214`) and stops it by the loop's wall budget. The arm and its hours are arguments, so `anvil.runs relaunch` repeats them.

**The arms differ in one block of that script and nowhere else.**

| Arm | Loop name | The block | Seed base | Port |
|---|---|---|---|---|
| Control | `m13-control` | `--search-recipe "$RECIPE" --search-alloc head --search-floor 0.1 --arms-lookahead on` | 20261201 | 50140 |
| Search off | `m13-nosearch` | empty: no recipe, so no `-search` on the workers, no search-row terms in the trainer, no with-lookahead read | 20261202 | 50144 |
| Soft targets | `m13-soft` | the control's block plus `--soft-frac <dose> --soft-temp <T> --soft-carry-w` | 20261203 | 50148 |

**Every other flag is the big run's segment-5 string** (`scripts/big_run_chain.sh`): 480 games per iteration, half against heuristic seats, 24 workers on 2 servers, the ADR-0119 rung-2 value recipe, the anchor at weight 0.1 drawn every 32 steps with its pause line at a gap of 0.15, the Spearman floor at 0.30, the run-distribution bank read with no floor.

### 2. What departs from the big run's string, in every arm

- **`--mc-frac 0.1`** (pin 7) and the one-queue generation (ADR-0134).
- **`--server-args "--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3"`**, the merged jar's ability table.
- **`--rl-workers 12`**, where the big run ran 4. It changes the loader's parallelism and the interleave of one seeded schedule, not the recipe. The script halves it and reruns if the memory watchdog trips.
- **`--train-mem-floor-gb 24`**, where the big run had 40. The learner now peaks near 21 GB (ADR-0134, section 4), and a 40 GB floor would hold the step whenever the desktop is in use.
- **The distillation and allocation weights are calibrated at each arm's own first iteration and carried from there.** The big run carried weights calibrated at its iteration 0, and its policy-gradient magnitude had since fallen 18%. A fresh loop restores the shares the recipe names (0.05 and 0.02).
- **Each arm starts with an empty replay window.** It fills over the first four iterations, the same in every arm.

### 3. Order, and what shares the box

**The arms run one at a time, in the plan's order: control, search off, soft targets.** Equal box time is each loop's accumulated wall under `--wall-hours 168`. A second calibrated job beside an arm would tax that arm alone, so none runs. Reads that belong to no arm (the head-to-head reads, the dose ladder) run between arms.

**The control's first step is a day-zero read on the in-loop instrument:** `iter-405` on the in-loop read's seed base and pairs, 200 games per seat, network alone. It runs before the loop and is outside the wall budget. The "control falls" kill condition is read against it.

### 4. The pre-registered reads

**The verdict is the plan's and is not changed here.** Each arm's final checkpoint plays the control's final checkpoint head to head, network alone, decoder masked, on the pinned jar:

- `scripts/h2h_read.py --games 2500` (5,000 games over the two seat assignments), 24 workers, 2 servers, launched with `--quiet-box`.
- Seed bases: 20261211 for search off against the control, 20261212 for soft targets against the control. Neither has been used.
- **The bar is 2 standard errors, 1.1pp.** An arm inside the band is reported as level, with the power statement beside it.

**The continuity number** is each final checkpoint against the plain heuristic on the 11-07 confirm's seeds, 5,000 games, so it pairs game for game with day-zero's 0.6064 ± 0.0069.

**The in-loop reads** (every 5 iterations, 200 games per seat on fixed seeds) are trend instruments. A fixed-subset read is one observation. They feed two rules only: the "control falls" kill condition, and pin 1's watch on the search-off arm for an early, clear separation.

**"Control falls," made operational.** At the in-loop read nearest 84 hours of loop wall, the control's network-alone winrate is more than 2 standard errors below the day-zero read on the same seeds. The difference is paired game for game if the two reads' seeds match, which is checked at the first in-loop read; otherwise it is unpaired, and 2 standard errors is about 7pp.

### 5. The power statement

- **The read resolves 0.55pp** at 5,000 games head to head.
- **A week moved about 1.5pp** at the big run's slope, and the big run's last segment moved nothing (0.5019 ± 0.0055 between `iter-405` and `iter-513`). The control is expected to move little.
- **Games each arm produces** (*estimates*): the control about 110 to 120 iterations, 55,000 games, at the big run's 4,580 s of generation and 442 s of training per iteration, less the queue's saving and the learner's faster load, plus the Monte Carlo share. The search-off arm about 3.5 times that.
- **What the design cannot separate:** the search-off arm's result from its extra updates (pin 8; the equal-updates arm follows if it wins), and an arm's effect from one seed of training. Each arm is one run.

### 6. The soft-target term (built; its definition and dose are proposed)

**What is built.** `rl.py --soft-frac` adds one loss term, off by default. With it off the loader builds nothing and the learner's replay of a stored iteration matches the earlier run to GPU noise.

- **Which windows.** A searched priority window where the natural line was played, the acting rule did not fire, and the search's margin is under the bar. This is the population of the gate's un-acted slope (+0.351 ± 0.073). It needs two or more options with a value; voided and skipped options are left out.
- **The target.** The policy's own distribution over the valued options, detached, tilted by the search's values: t ∝ π · exp(q / T). The loss is KL(t ‖ π), capped at 2 nats per window.
- **Why a tilt and not a softmax of the values.** A softmax of the values was built first. On a stored iteration its KL sat at the cap (2.9 per trajectory against the tilt's 0.05). Most of it was a sharp policy being pulled toward uniform on options the search values alike. An auxiliary target's shape is a behavioral prior (ADR-0076), and that one says "be less sure". The tilt leaves the policy alone where the values are equal and moves it only along the search's ranking.
- **The weight** is set as a share of policy-gradient mass, calibrated at the arm's first iteration and carried, with a share guard at three times the target. This is the distillation term's mechanism.
- **Its first numbers,** from a learner replay of a 96-game iteration under `iter-405` at a 0.05 share: about 17 soft windows per trajectory against less than 1 acted window; trunk gradient norm 0.05 against the policy gradient's 0.32.

**Proposed, for the user:**

- **Temperature 0.1,** the acting bar: one bar of value difference is one nat of tilt. The gate's slope says about a third of a shallow difference is realized, so the tilt overstates the evidence threefold at this setting and the weight is what prices it.
- **The dose ladder** (the plan: "its target weight is pinned from a short dose ladder before the arm launches"). Three shares, 0.02, 0.05 and 0.15, each a 24-hour loop from `iter-405` on the arm's own settings, read network alone against the heuristic at 2,000 games on one seed set, with the control's checkpoint at the same wall hour as the reference. The arm takes the highest dose that is not below the reference by 2 standard errors. If every dose is, the plan's kill condition applies and the arm is not run. It costs about three box-days and runs after the search-off arm.

### 7. The smokes

**Each arm's loop ran two iterations of 96 games from `iter-405` on the arm script,** with the Monte Carlo share and an in-loop read every iteration (`m13s-nosearch`, `m13s-soft`; the control's path is the soft arm's with the term off, and Build 2's `b2loop` ran it).

- **Soft targets: complete, no battery anomaly, no guard.** The loader joined about 16 soft windows per trajectory (`soft_n` 16.2, `soft_raw` 0.040). The search join matched 3,130 of 3,130 rows. A 96-game iteration has fewer optimizer steps than the 50-step calibration, so the smoke never applied the term; section 6's replay, calibrated over 10 steps, is the evidence that it applies.
- **Search off: iteration 0 complete, halted at iteration 1 by the veto guard.** 124 vetoes against iteration 0's 76 (a rate of 0.029 against 0.018; the line is 1.5 times). Generation took 250 s and training 88 s. This is open item 4.
- **The leak guards found nothing:** 0 of 7,767 comparisons across both smokes.
- **Generation servers log "nothing to decide" on the target and order surfaces.** 93 and 33 asks in the search-off smoke's two iterations, 66 and 22 in the soft smoke's, 12 and 26 in `b2loop`. Each falls back to the heuristic. None appears in a read's servers or on the old jar. It is open item 5.

## Consequences

- **Build 3's first arm launches on these settings.** The search-off arm follows at the control's wall stop, on the same script.
- **Open for the user, none of which blocks the control** (item 4 is wanted before the search-off arm, item 1 before the ladder):
  1. Section 6's definition, temperature and ladder.
  2. **The search-off arm and the anchor's pause line.** The anchor draws once per 32 optimizer steps, so an arm with 3.5 times the steps draws 3.5 times the bank in a week. `iter-405` starts at a train-minus-holdout gap of 0.096, the big run's fifth segment took it to 0.119, and the pause line is 0.15. The arm will probably pause on it. A pause spends no box time; it needs a relaunch. The alternative is `--anchor-every 112` for that arm, which holds the bank's draws per box-hour equal and changes the value recipe per step. The recommendation is to leave 32 and take the pauses: the arm is already pinned as "no search, more updates", and the anchor per step is part of an update.
  3. **Build 4 beside the arms.** Its desk work is free. Its box jobs (the truth stream's rollouts, a critic's training) would tax whichever arm is running. The recommendation is to run them between arms.
  4. **The veto guard on the search-off arm.** With no search a 96-game iteration has about 100 vetoes, a fifth of the searched arms' count, and they cluster by game. The smoke's 1.6-fold step between two iterations is probably that noise; at 480 games the count is five times larger and the line may still be met by chance over 400 iterations. A false halt costs a relaunch and no box time. The recommendation is `--guard-veto-mult 2.5` for that arm alone, decided before it launches; the guard is not part of the recipe.
  5. **The "nothing to decide" asks.** They are about 0.2% of a generation server's asks and the same in every arm, so they do not bias the comparison. They are not attributed: no played game's census records a fallback, which points at game copies (the Monte Carlo opponent's or the sampled seats'). The recommendation is to attribute them on the control's first iteration's logs, at the desk, and route a fix to the next boundary.
- **No standing rule is born.** The tilt's reason is ADR-0076's rule applied.
- **Routed:** the quickstart gains the soft-target flags when the arm's dose is pinned; until then the term is this ADR's.

## Addendum (2026-11-20, evening): the user accepts the four proposals

- **Section 6 is accepted:** the tilt, temperature 0.1, and the dose ladder (0.02, 0.05, 0.15; a 24-hour loop each, after the search-off arm).
- **The search-off arm launches with `--guard-veto-mult 2.5`** and keeps `--anchor-every 32`, taking the pauses.
- **Build 4's box jobs run between arms.**
- **The veto line is not yet in `scripts/m13_arms.sh`.** The control is running that file, and a running bash driver is not edited. The change is made at the arm boundary, before the search-off launch.
- The smokes' data is the user's to delete; section 7 holds their figures.

## Addendum (2026-11-22): a promotion gate on each arm's final checkpoint

Written during the control arm, at 35 loop hours, before any arm's final read exists. The user decided it.

- **Each arm's final checkpoint is read for promotion at its close.** The gate is section 4's continuity number: network alone against the plain heuristic, 5,000 games on the 11-07 confirm's seeds, paired game for game against `iter-405`'s 0.6064 ± 0.0069. A checkpoint clears if the paired difference is above 2 standard errors.
- **Two reads sit beside the gate and do not gate.** The Monte Carlo opponent read (`iter-405`: 0.5099 ± 0.0071, [ADR-0129](ADR-0129-m13-monte-carlo-opponent.md)) and the held-out precon read (`iter-405`: 0.4078 ± 0.0069, [ADR-0130](ADR-0130-m13-held-out-precon-read.md)), each on `iter-405`'s seeds. They show a gain against the heuristic that is a loss elsewhere. A paired loss of more than 2 standard errors on either holds the promotion for the user's call.
- **A cleared gate promotes,** unless the run itself is suspect. If more than one arm clears, the head-to-head read of section 4 picks between them.
- **Every arm of this build still starts from `iter-405`.** A promotion mid-build moves the checkpoint of record and nothing else. The search-off arm, the dose ladder, the soft-target arm and any equal-updates arm keep `iter-405` as their warm start, or the arms stop being comparable.
- **The next experiment starts from the best of these.** Whatever follows Build 3's arms takes the promoted checkpoint as its warm start, not `iter-405`.
- **The reads run between arms,** with the head-to-head reads, on an idle box. No arm is taxed.

## Addendum (2026-11-24, evening): the control resumes behind an attack-target mask; arms are 84 loop hours, reads are 20,000 games

The control halted on the divergence guard at iteration 60 (78.7 loop hours). The running record of 11-24 holds the attribution. The user decided what follows, before any arm's final read exists.

- **The control resumes from `iter-056`** (73.7 loop hours), the last checkpoint before the model began aiming attacks at lands and creatures. Iterations 57 to 60 are discarded.
- **The attack-target head is masked to legal targets** in serving and in the learner, in every arm. The mask and its proof get their own ADR. The proof is empirical: an early iteration replayed with the mask plays identical games, since the model named no illegal target there.
- **Arms are 84 loop hours, not 168.** Length buys effect size, and from `iter-405` the recipe gained about 1pp a week at best (the big run's ladder: +1.33 ± 0.54pp over its last gaining stretch, then nothing). A week was not well powered for a small difference, and a large one shows early.
- **The head-to-head reads are 20,000 games, not 5,000.** Four times the games halves the standard error. The bar stays at 2 standard errors, about 0.55pp. If the effect grows in proportion to training time, this detects what a week-long arm with a 5,000-game read would. The proportionality is assumed, not measured.
- **One extension rule.** If an arm reads between 1 and 2 standard errors from the control at 84 hours, that arm and the control both continue to 168 hours and are read again. A result under 1 or over 2 ends the arm at 84.
- **Unchanged:** every arm starts from `iter-405`; the promotion gate of the second addendum (5,000 games paired against `iter-405`); the dose ladder's 24-hour rungs; the "control falls" rule, which is now read at the in-loop read nearest 42 loop hours and has already passed (iteration 34, at 45.1 loop hours: 0.5850 against day zero's 0.5825).
- **Noted for the next experiment's design, not decided:** arms that start from an earlier checkpoint, where the recipe gained 3.9pp a week, would make an ingredient's effect larger. The user's caution stands with it: faster growth early does not show that a technique helps at the plateau.

## Addendum (2026-11-25): the control's close, and a yield guard for the remaining arms

- **The control arm is closed and level with `iter-405`.** `m13-control/iter-064`, 84 loop hours. Its promotion read is +0.30 ± 0.67pp on the plain heuristic, +0.02 ± 0.70pp on Monte Carlo and −0.06 ± 0.66pp on precons, paired, 5,000 games each. No promotion. It is the reference for the arms' head-to-head reads.
- **A game the clock draws during a GPU yield is voided.** When a foreign job holds the GPU the harness starts no new game, and the games in flight slow down and some reach the 20-minute game clock. The control recorded those as draws and trained on them (about 17, 13 and 8 per 480 games on yielded iterations against 0 to 4 otherwise). From the search-off arm on, the harness marks such a game `yield_clock`; the learner skips it and no report counts it as a draw.
- **It is a void, not a replay or a stopped clock.** The running record's entry of 11-23 routed "the clock stops during a yield, or the game is replayed on its seed". The clock is the engine's, so stopping it is a fork change. A replay under search needs a second set of behavior-policy rows merged for a live server. A void needs neither and loses about 30 games in 20,000.
- **It does nothing on a box that never yields,** so the arms keep one rule. The difference from the control is confined to yielded iterations: the control's clock draws under yield stay in its data.
- **What decides a void:** the game's row has `draw_clock`, and its span (its end as the harness first sees it, less its length, with 70 seconds of slack) overlaps a window in which a foreign GPU job was detected. A memory hold or a manual YIELD file opens no window.
- **Not covered:** a game slowed by a yield that still finishes; a harness resumed after a stop does not judge games that finished before the stop. The count-based game limit, after the arms, replaces the guard.
- **Proof:** `tests/test_harness_queue.py`, three tests. No live yield has exercised it.

## Addendum (2026-11-27): a second control on the corrected recipe runs before soft targets

**The order of Build 3 changes, on the user's word.** After search off closes, the next arm is a second control, not the soft-target ladder.

- **Why.** The first control closed level with `iter-405` (the addendum above). A codebase audit the same week found defects in the training signal, re-measured in its [review](../ops/audit-review-2026-11-27.md): the X head's log-probability and entropy counted at every cast (31% of recorded entropy in `m13-control/iter-064`), the allocation term trained without its sampling weights (tau 0.038 to 0.0078 over the control), and the Monte Carlo opponent's rollouts answered by the live bridge.
- **The arm.** The recipe of record with the X mask, the two model corrections and the loss weighting, on a fork pin that carries the bridge isolation, the mode gate's quiet probe and the per-option X flag. From `iter-405`, 84 loop hours, 480 games per iteration.
- **The reads are the ones this ADR already pins.** Head to head against `m13-control/iter-064`, network alone, decoder masked, 20,000 games, bar 0.55pp. The promotion gate of the 11-22 addendum against `iter-405`.
- **The jar differs between the two controls' generation.** The head-to-head is played on the new jar by both checkpoints. Figures against the Monte Carlo opponent are read on the new jar on both sides and do not compare with the old jar's.
- **The arm bundles.** A cleared bar says the corrected recipe trains better on the corrected engine, not which correction did it. Attribution is ablation arms on the second control.
- **Soft targets and its ladder follow**, on the corrected recipe, read against the second control. Search off is read against the first control, as launched.
- **To pin at launch, not here:** the fork pin and its proof, the exact flag string, and the seeds.

## Addendum (2026-11-30): search off's close: it loses to the control

- **Search off is closed and loses.** `m13-nosearch/iter-177` (84 loop hours, 178 iterations) scores 0.4741 ± 0.0028 head to head against `m13-control/iter-064` on 20,000 games, seed base 20261211, network alone, decoder masked. That is 2.59pp under level, 9.3 standard errors, against a bar of 0.55pp. 9,387 wins, 10,422 losses, 185 draws; 3 crashes and 3 skipped games leave the denominator (19,994 scored). By seat assignment the score is 0.468 and 0.480.
- **No extension.** The result is past 2 standard errors, so the arm ends at 84 hours (the 11-24 addendum's rule).
- **No promotion.** Against `iter-405`, paired, 5,000 games each: −1.91 ± 0.74pp on the plain heuristic (0.5870 ± 0.0070), −2.10 ± 0.75pp on Monte Carlo (0.4860 ± 0.0071), +1.11 ± 0.68pp on precons (0.4114 ± 0.0070).
- **The precon figure reads level, not a gain.** The pairing covers the 4,885 games both arms finished with a winner. Search off drew 99 precon games against the control's 25 (85 at the window cap against 20), and the pairing drops them. Over all 5,000 games the winrates are 0.4114 and 0.4078, a gap of 0.36pp.
- **What it says.** At equal box time, the loop without search ran 2.7 times the iterations and games and ended about 2 to 2.6pp weaker on its own pool. The searched recipe held level over the same hours. Search is doing work in the recipe that more network-alone games do not replace.
- **What it does not separate.** The arm changes two things at once: no search targets, and 2.7 times the optimizer steps (pin 8). The loss may come from either. The equal-updates arm was registered to follow a win, so it is not triggered; whether to run it is a scoping question. Each arm is one run on one seed.
- **Signs in the arm's own telemetry (exploratory).** The anchor's memorization gap ended at 0.144 (the control never passed 0.10). `kl_mu` spiked four times and ended at 0.055 (the control ended at 0.010). The last in-loop read was the run's lowest. Search off drew more games than the control in the plain read too (44 against 31).
- **Equal box time held.** Search off used 84.26 loop hours, of which 3,605 s of read-time yield (iterations 4 and 144) were charged to its clock: 83.3 productive hours. The control used 83.44 and had no read-time yield. Generation crashes: 22 in 85,431 games against the control's 8 in 31,197, the same rate.
- **Run conditions.** No game was voided in any read. The reads were paused on 11-29 from 16:23 to 20:47 for a reboot and the user's game; the pins were unchanged. The promotion read's stages were complete before the pause. The head to head restarted from game 0, because `h2h_read.py`'s one-queue path does not pick up its earlier run directories; the 1,684 games played before the pause are not in the score. Games 1218, 5673 and 6216 of seat assignment 0 killed their worker twice and were skipped.
- **Reports:** `data/runs/m13-promo/ns/promo.md`, `data/runs/h2h-ns-ctl-h2h.json`.
- **Next:** the plan's merge step, the fork proofs and the second control, each on the user's word (the 11-27 addendum).

## Addendum (2026-11-30, late): the entropy floor, how a drawn game is scored, and the dose ladder's rule

On the user's word, after the independent review ([neon-review-2026-11-30](../ops/neon-review-2026-11-30.md)).

- **Every arm on the corrected tree runs `--ent-floor 0.05`.** The X mask takes the X head's entropy out of the composite (37% of it in one iteration before the mask, under 1% after), and the 0.08 floor was set on the composite with it. The first control and search off ran 0.08. This is a fourth difference between the two controls, tied to the X mask.
- **One scoring rule for the reads, replacing three.** Until now the winrate report counted a draw and a crash as losses, the promotion gate's pairing dropped both, and the head to head counted a draw as a half.
  - A draw the rules produced scores a half.
  - A crashed or yield-voided game is void: it leaves both sides of a pair.
  - A game the window cap or the clock ended, against a fixed opponent, is not a win. This matches the trainer's reward (1 for a win, 0 for a loss, a draw or a cap). The half-credit figure and each arm's cap count are reported beside it.
  - In a head to head a capped game stays a half: both seats are networks.
  - The pairing covers every game that is void on neither side.
  - **Why.** Nearly every draw on file is a cap, not a result: 44 of 44 in search off's plain arms, 27 of 27 in `iter-405`'s, and all but 2 or 3 in 5,000 on precons. Dropping them or halving them credits a checkpoint for stalling; search off's precon leg read +1.11pp paired where the gap over all games was +0.36pp.
  - **Not yet built.** `paired_arms.py` and `arms_report.py` change before the second control's close. Search off's and the first control's reads stand as scored.
- **The dose ladder screens; it does not select** (replaces section 6's rule, "the highest dose that is not below the reference by 2 standard errors").
  - The arm's dose is named in advance: 0.05.
  - A rung can only reject a dose: its telemetry leaves the envelope (`kl_mu`, entropy, the soft term's share, a guard trip), or it loses by more than 2 standard errors. A rejected 0.05 moves down to 0.02, never up.
  - Each rung is read head to head against the second control's checkpoint at the same loop hour, about 5,000 games (standard error near 0.55pp), not at 2,000 games against the heuristic.
  - **Why.** At 2,000 games a standard error is about 1.1pp, so the old rule passed anything short of a 2pp loss and then took the highest dose. A 24-hour rung can show that a dose is unstable or clearly harmful; it cannot rank doses a point apart.
  - **To pin before the ladder launches:** the envelope's numbers, from the second control's own first 24 hours.

## Addendum (2026-11-30, 22:24): the second control is launched (`m13-control2`)

The pins the 11-27 addendum left for launch.

- **The tree.** Main at `3451eb5`: the merge of `m13-control2` (the X mask and its trainer fix, the loss weighting, the two model corrections, one scoring rule for the reads, the stale-counts fix). Suite 542 passed. The other five audit changes are on `audit-arms` and are not in it.
- **The fork pin and its proof.** `24598437de`, jar `data/runs/m13-pin-a/forge-audit-a2.jar` ([ADR-0138](ADR-0138-m13-rollout-seat-isolation-pin.md)): forkcheck 500 of 500; the first-iteration gate passed on it (`m13-gateproof`); the X mask smoke passed on it (`m13-xmask-smoke`).
- **The command.** `bash scripts/m13_arms.sh control2 84` under `anvil.runs launch --resume-on-gone --stall-min 180`. Seed base 20261204, port 50152, 84 loop hours, 480 games an iteration, from `big-run/iter-405`, `RL_WORKERS` 12, first-iteration gate on, day zero on.
- **The flag string is the first control's with one change: `--ent-floor 0.05`** (was 0.08; the late addendum above). Everything else in `m13_arms.sh` is as the first control ran it, `--penalty 0.02` included.
- **Its differences from the first control, in full:** the three corrections, the entropy floor, the jar, the seed, and the reads' scoring rule (which changes what the in-loop read reports, not what is trained).
- **Its reads.** Head to head against `m13-control/iter-064`: 20,000 games, seed base 20261211, both checkpoints on the pin's jar, bar 0.55pp. The promotion read against `iter-405`'s arms on the pin: plain 0.5982, Monte Carlo 0.4985, precon 0.4095 under the scoring rule (`promo-i405pinarm-*`, `pamcckarm-*`, `promo-i405pin-pcarm-*`). The gate is the plain leg's paired difference above 2 standard errors.
- **What a result can say** is unchanged from the 11-27 addendum: a cleared bar says the corrected recipe on the corrected engine trains better, not which correction did it. It is one run on one seed.

## Addendum (2026-12-05): the second control's close: level with the first control, no promotion, and a final iteration that lost 2pp to its batch order

- **The second control is closed and reads level with the first.** `m13-control2/iter-063` scores 0.5040 ± 0.0027 head to head against `m13-control/iter-064` on 20,000 games (19,993 scored; 9,991 wins, 9,827 losses, 175 draws, 5 crashes, one game skipped in each seat assignment), seed base 20261211, pin `24598437de`, network alone, both checkpoints served with the merged jar's ability table. That is +0.40pp, 1.5 standard errors, under the bar of 0.55pp. By seat assignment the score is 0.496 and 0.513.
- **The head to head ran on `iter-063`, chosen after the fact under a rule set before `iter-063` was read.** The rule (running record, 12-05; the user agreed): `iter-063` replaces `iter-064` in the head to head if it beats it by more than 2 standard errors on the paired plain stage. It did: +2.06 ± 0.64pp. `iter-064` has no head to head.
- **No promotion.** The pre-registered checkpoint is `iter-064`. Against `iter-405` on the pin, paired, 5,000 games each: −1.32 ± 0.71pp on the plain heuristic (0.5852 ± 0.0070; the gate), −1.62 ± 0.72pp on Monte Carlo (0.4826 ± 0.0071), −1.44 ± 0.64pp on precons (0.3951 ± 0.0069). `iter-063` reads +0.74 ± 0.69pp on the plain stage (0.6056 ± 0.0069), which does not clear the gate either; it has no Monte Carlo or precon read.
- **Iteration 64 lost about 2pp to its batch order.** Retrained from `iter-063` on the same stores under `--seed 264`, the iteration reads 0.6022 ± 0.0069 on the plain stage: +1.74 ± 0.62pp over the loop's `iter-064` and −0.34 ± 0.49pp against `iter-063`. Mean `kl_mu` over the iteration was 0.020 in the loop, 0.020 again under the loop's seed, 0.014 under seed 164, 0.009 under seed 264, 0.002 on the fresh games alone and 0.014 on the replay alone. Choice entropy stayed at 0.087 to 0.093 and no guard fired: the loop's `kl_mu` guard is 0.06.
- **What it says.** The corrected trainer and server (the X mask, the loss weighting, the two model corrections) at the 0.05 entropy floor on the pin train a control that neither gains nor loses against the first. The searched recipe again holds `iter-405`'s level over 84 loop hours and does not pass it.
- **What it does not say.** Which correction does what: the arm changes them together, with the floor, the jar and the seed (the 11-27 addendum). It is one run on one seed. The order effect is one retrain and one read.
- **The arm's course (exploratory).** Twelve in-loop reads after the early drop average −0.4pp against day zero (400 games each, paired). The early drop (iterations 3 and 4: `kl_mu` to 0.040, choice entropy to 0.140, an in-loop read of −6.50 ± 2.22pp) passed by iteration 9 without intervention; ablations ruled out the floor, the loss weighting, the auxiliary terms, the penalty and the X mask in the trainer, and showed the rise needs fresh games and replay together. A second small entropy episode at iterations 29 to 33 turned back alone. [Neon's review](../ops/neon-kl-review-2026-12-01.md) found `kl_mu` not comparable across the two controls: the X factor carried about half of it on the first control, so the unchanged 0.06 guard is about twice as loose on this tree.
- **Equal box time held within an hour.** The loop closed at 85.04 loop hours with 0.60 h of yield excluded, 65 iterations (the first control: 83.44 hours, 65 iterations). The relaunch of 12-04 19:54 did not charge the interrupted iteration 62's generation to the budget. Three pauses: 12-01 05:09 to 14:45 (this session's own trip line, tighter than the loop's guard and not needed), 12-02 and 12-04 for system updates (no pinned package changed, no reboot).
- **Search off's close in this light.** Its verdict was read on `iter-177`, taken with `kl_mu` at 0.055 after four spikes. Its head to head was also served with the checkpoint's own ability table (`abil-cf2ca6ba-b4s-qwen3`) on a merged jar, because the launch passed no `--abilities`. Its 0.4741 is 9.3 standard errors under level, and a 2pp accident does not cover a 2.6pp loss with certainty either way. Whether to reread search off on an out-of-spike checkpoint with the merged table is a scoping question for the user.
- **Routed, none decided.** A guard that sees an iteration like 64 (candidates: a tighter `kl_mu` line with a retrain under another seed on a trip; a verdict checkpoint chosen by a rule fixed before the run; less weight or a lower learning rate on replay rows). Which batches carry the excursion (it begins near step 60 of 340 under seed 64) and why replay rows carry it. The wall budget's accounting across a `pause --now`. `h2h_read.py` and the promotion read defaulting to the merged jar's ability table. The entropy penalty by segment and the listed reruns of iteration 3, which the iteration 64 result makes less pressing.
- **Reports:** `data/runs/m13-promo/ctl2/promo.md`, `data/runs/m13-promo/ctl2-i063/promo.md`, `data/runs/m13-promo/ctl2-i064c/promo.md`, `data/runs/h2h-ctl2i063-ctl-h2h.json`, `data/training/m13-control2/analysis/analysis.md`, `data/runs/m13-control2-abl64/`.
- **Next:** the scoping of the arm after it (soft targets and its dose ladder, read against this control), on the user's word.

## Addendum (2026-12-05, evening): a correction to the close, after two independent reviews

- **"Iteration 64 lost about 2pp to its batch order" is withdrawn.** `--seed` redraws the 33% replay subsample before it shuffles, so the seed-264 retrain trained on different replay games as well as in another order ([Neon's review](../ops/neon-review-2026-12-05.md), 1.2; checked in `rl.py`). The retrain's figure stands: +1.74 ± 0.62pp over the loop's `iter-064`. The cause is the seed's replay draw, its order, or both, and is not separated.
- **The 11-24 extension rule applied and was not mentioned.** The head to head read t = +1.51, between 1 and 2 standard errors. It is neither run nor waived here; the user decides.
- **The battery's anomalies belong in the close.** 62% of the changed cast decisions went from cast to pass, against 37% in the first control, and capped games on the plain read rose from 25 to 41 (`iter-063`) and 50 (`iter-064`).
- **The with-lookahead in-loop reads were level with the network alone** (−0.05 ± 0.70pp over 13 reads, clustered by seed; the first control +1.17 ± 0.72pp). This bears on the soft-target arm and is routed to its scoping with the reads listed in the [running record](../design/m13-running-record.md), 12-05 evening.
- **The addendum above is otherwise unchanged:** the reads, the level head to head and no promotion.

## Addendum (2026-12-07): search off does not lose to the control; its close was read on a spiked checkpoint, and its pre-spike average is promoted

This corrects the addendum of 2026-11-30 ("search off's close: it loses to the control"). That addendum's figures stand as measured; its verdict does not. The reads are in the [running record](../design/m13-running-record.md), entries of 12-06 and 12-07.

**What was wrong.** The close read `m13-nosearch/iter-177`, the arm's final checkpoint. Iterations 174 to 177 sit in a divergence spike (mean `kl_mu` 0.042 to 0.055, against 0.016 at iteration 173). The verdict was a measurement of that checkpoint, not of the arm.

**The evidence.** Every read is on the pin `24598437de` with the merged ability table.

| read | checkpoint | result |
|---|---|---|
| head to head against `m13-control/iter-064`, 10,000 games | `iter-177` | 0.4739 ± 0.0040 |
| the same | `iter-173` | 0.5131 ± 0.0039 (t +3.35 against a half) |
| plain against `iter-405`, 5,000 games paired | average of `iter-169` to `iter-173` | +1.44 ± 0.71pp |
| Monte Carlo, the same | the same | −0.33 ± 0.72pp |
| held-out precons, the same | the same | +2.78 ± 0.69pp |

- **The serving did not cause it.** The 11-29 head to head on the earlier jar and the checkpoint's own ability table gave 0.4741 ± 0.0028 for `iter-177`; the pin gives 0.4739.
- **The checkpoint did.** `iter-173` and `iter-177` are 3.92 ± 0.56pp apart against one opponent on one seed base, four iterations apart.

**The verdict, corrected.** Search off does not lose to the control. Out of its spike it scores 1.31 ± 0.39pp over the first control head to head, and its five-checkpoint average clears the promotion gate that neither control cleared. The claim of the 11-30 addendum, that the search produces the recipe's gain, has no support in these arms. The reverse claim, that the search costs strength, is not established either: it rests on one checkpoint and one average, both chosen after the close, against a first control that ran on an earlier jar and trainer.

**The promotion (the user, 12-07).** `m13-nosearch/avg-169-173`, the weight average of `iter-169` to `iter-173` (`scripts/avg_ckpts.py`), is the checkpoint of record. The gate of the 2026-11-22 addendum was written for an arm's final checkpoint. This checkpoint was chosen after the close, on `kl_mu` alone and before it was read; the user promoted with that known.

**What this leaves open, for the next scoping.**

- **The recipe of record is unchanged.** It still includes the search, at about five times the worker time of search off. Whether the next arm keeps it is the user's decision; these arms give no reason for the cost.
- **The checkpoint an arm is judged on.** Both closed arms after the first control were read on a final checkpoint 2 to 4 points under its neighbours (`m13-control2/iter-064`, `m13-nosearch/iter-177`). Proposed, not decided: every arm's verdict is read on the weight average of its last five checkpoints, fixed in the arm's record before launch. In the second control that average read level with `iter-405` (−0.02 ± 0.69pp) where the final checkpoint read −1.32 ± 0.71pp.
- **The spike itself.** Why search off diverged over its last four iterations, and whether it recovers, is not read.
- **Lookahead on the new checkpoint.** `iter-405` with lookahead reads +2.32 ± 0.55pp over its network alone; the second control's checkpoints read level. The promoted checkpoint has no such read.

## Addendum (2026-12-07, afternoon): corrections to the morning's addendum, after an independent review

The review is [neon-review-2026-12-07](../ops/neon-review-2026-12-07.md); each point below was rechecked by the launching session. The corrected verdict stands and is tighter than written: paired on seed, `iter-173` is +3.91 ± 0.48pp over `iter-177` against the first control (Neon's figure), and the two servings of `iter-177` differ by +0.06 ± 0.30pp.

Four statements about the promoted checkpoint were wrong or incomplete.

- **How it was chosen.** "Chosen on `kl_mu` alone and before it was read" is true of the average and omits that it was built after its endpoint `iter-173` had won its head to head. The plain read is therefore a read of a checkpoint selected on a correlated win.
- **"Pre-spike."** Iterations 164 to 167 had already spiked (mean `kl_mu` 0.043 to 0.032) and 169 to 172 sat at 0.028 to 0.022, about twice the median of iterations 140 to 154 (0.012). The average lies between two spikes.
- **The plain pass turns on the unit.** By games it is +1.44 ± 0.71pp (t +2.03). Clustered by game index over the two seatings, the unit the head to head uses, it is +1.42 ± 0.71pp (t +1.99).
- **The comparison with `iter-177`'s promotion reads.** Those (−1.91, −2.10pp) were on the jar before the pin with its references and scoring rule; they are not on one scale with the average's reads on the pin.

One more fact bears on its use: the checkpoint's config carries `iter-173`'s allocation threshold, fitted 2026-11-07, so a searched read or arm from it must refit the threshold.

The promotion is not withdrawn here; that is the user's decision. The review's proposed test is a head to head of the average against `iter-405` and a plain read, both on fresh seeds.

## Addendum (2026-12-10): the soft-target arm is deferred by name, and search off has an arm record

**The soft-target arm (`m13-soft`) and its dose ladder were not launched and are deferred** ([ADR-0139](ADR-0139-m13-closeout.md), decision 4; the user's acceptance of 12-10). The arm distils a search that the control and search-off arms did not learn from. Its question moves to the lookahead-distillation pilot of the v2 pre-charter work: whether the +2.32 ± 0.55pp that lookahead adds to `iter-405` distils into the network alone. The term stays built and off by default (`rl.py --soft-frac`); seed base 20261212 is unused.

**Search off's arm record is [m13-nosearch.yaml](../data/arms/m13-nosearch.yaml), written at the close and not at launch**; its packet is [docs/generated/arms/m13-nosearch.md](../generated/arms/m13-nosearch.md). Its rules resolve as the addenda of 12-06 and 12-07 decided them.
