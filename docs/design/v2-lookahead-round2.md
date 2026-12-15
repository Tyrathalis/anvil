# The lookahead pilot's second round: does a second step of the same recipe add again?

**Doc status:** living · a follow-up to the [lookahead pilot](v2-lookahead-pilot.md) (registry `O-089`); **it ran 12-14 22:23 to 12-15 09:23 and closed on line 5: the second step does not add at this size ([the result](#the-result-12-15)). The user agreed 12-14 to its lines and its shape as written below.**

The pilot showed that one step of training `iter-405` toward lookahead's values makes the network alone stronger against the heuristic, by about +0.3 to +1.9pp. This read asks whether the same step, taken again from the network the first step made, adds again. It is run because the answer shapes how the engine source is built in the test of v2's three sources (`O-011`): a gain that adds makes the engine a loop to build, and a gain that does not makes it a single sharpening. `iter-405` is at its plateau now, and v2's own network will not reach one for weeks of box time, so the question cannot be asked sooner another way.

## What it is

The pilot's recipe is repeated once with the pilot's served T 0.05 network in `iter-405`'s place. That network is `data/runs/lookahead-pilot/fit/fit-T0.05-lr1e-05/step-2000.pt` (sha256 `39697191…`), called `la-T05` here; the network this round makes is called `la-R2`.

1. **The games.** `la-T05` plays 5,000 games with lookahead on priority options and the same 5,000 without, against the plain heuristic, on the 500 matchups the pilot drew for a second tranche and never played (`data/pool/lookahead-pilot/pairs-t2-20270502.txt`, seed base 20270502). They are off the evaluation schedule and share no matchup with the pilot's generation. The jar, the ability table and the serving are the pilot's, and so are the flags but for the allocation threshold (below). The lift and the allocation's recall are read as the pilot read them.
2. **The fit.** One dose, T 0.05, at one rate, 1e-5, for 4,000 steps with a checkpoint every 500, on this round's searched games and the pilot's anchor stores. The teacher of the fit is `la-T05`: the targets tilt its distribution, and the pilot's limits are read against it unchanged. The served checkpoint is picked by the pilot's rule. The pilot's other rates are left out because 3e-6 was never picked and 3e-5 was outside the limits at every checkpoint.
3. **The shakedown.** 500 games of `la-R2` beside `la-T05` on the same seeds, at seed base 20270519, with the pilot's four stops.
4. **The strength read.** `iter-405`, `la-T05` and `la-R2` each play 10,000 games against the heuristic on the evaluation schedule at two new seed bases, 20270517 and 20270518. No arm of the pilot is reused.

**Why the strength read plays all three networks again.** The pilot's `la-T05` arms are the arms it passed on, and it was the better of two doses, so they carry luck in its favour (the reviews put the selection alone at about +0.14pp). Pairing `la-R2` against those arms would take that luck off the second step's gain. New arms cost about 4 more box hours and also give the pilot's own gain a second, independent 10,000 pairs, which is the read both reviews asked for on its split between seed bases.

### The allocation threshold is refitted for the first step's network (decided 12-14, in the build)

The search decides which windows to spend lookahead on with an allocation head and a threshold, tau. A fitted checkpoint carries no threshold, on purpose: the fit moves the trunk under a frozen allocation head. So `la-T05` as the pilot wrote it cannot play the searched arm, and the round's teacher is a copy of it with a threshold record added and its weights proved identical tensor for tensor.

**The threshold is 0.0128, not `iter-405`'s 0.01855.** An offline read scored all 109,736 joined search rows of the pilot's generation under both networks:

| Network, tau | Weighted recall | Windows allocated |
|---|---|---|
| `iter-405`, 0.01855 (offline) | 0.909 ± 0.010 (0.908 as played) | 0.431 |
| `la-T05`, 0.01855 | 0.847 ± 0.010 | 0.339 |
| `la-T05`, 0.0128 | 0.901 | 0.421 |

`la-T05`'s allocation scores sit below `iter-405`'s on 99.8% of rows, so the old threshold would search a fifth fewer windows and change the recipe. M13's loop refitted tau to a recall of 0.9 at every iteration, so a refit at that pin is the recipe as it ran. The value is fixed at 0.0128 so that it does not move on a rerun. The fit's positives are `iter-405`'s search margins on `iter-405`'s games; the round's own recall, on `la-T05`'s games, is read and printed beside the pilot's 0.908 and has no line.

## What it does not ask

- **Whether the values or the perturbation made the gain.** No shuffled-value fit is played. The test of the sources carries its own control.
- **Whether a loop with a retrained value head compounds.** The fit trains toward lookahead's ranking and never sees an outcome, so the value head that scores round two's leaves is the one round one left. A second step that adds nothing here does not rule out a loop that refreshes its values between rounds.
- **Anything about v2's own network,** the head to head, or held-out decks. Neither a head to head nor a precon read is played.

## The lines (agreed by the user 12-14; written before anything is built or run)

Each line is on a t, not on a point estimate, after the pilot's lesson that a line on a point is fragile at these sizes. Errors are by game, with the matchup-clustered error printed beside.

1. **The lift on `la-T05`.** Under t = 1, lookahead's lift on this network is unconfirmed at this size, nothing is fitted, and the round stops there. At t = 1 or more the fit runs. There is no second tranche. The lift is printed beside the pilot's +1.72 ± 0.53pp; one read of each does not resolve whether it shrank.
2. **The fit.** If the checkpoint rule picks step zero, no checkpoint inside the limits learned the ranking, and the round stops with that said.
3. **The shakedown.** A stop is a stop, as in the pilot, and the round ends with it.
4. **The second step adds:** `la-R2` minus `la-T05` reads t = 2 or more on the 10,000 new pairs (about +0.7pp at the pilot's errors).
5. **The second step does not add at this size:** the same read is under t = 1 (about +0.35pp).
6. **Unclear** otherwise. It is reported with its interval. There is no doubling unless the user asks for one.
7. **Reported beside, deciding nothing:** `la-R2` minus `iter-405` (both steps together); `la-T05` minus `iter-405` on the new bases, alone and pooled with the pilot's 9,997 pairs; the fit's G beside the pilot's.

**What each outcome is taken to mean.**

- **It adds.** The engine arm of `O-011` is designed as a loop of several rounds, and the question of how many rounds a network can take becomes part of that test.
- **It does not add.** The engine arm of `O-011` is designed with a value refresh between rounds, or as a single step after another source, and that choice is talked over before `O-011` is written.
- **The lift is gone (line 1).** The first step used up what a two-roll lookahead sees on this network. That is the same reading as "does not add", reached sooner.

**Limits on those meanings (Astra's and Neon's review before launch, 12-14).** The lines stand as agreed; these say what each can bear.

- **A stop at line 1 does not show that lookahead is used up.** A lift under t = 1 on 5,000 pairs is unconfirmed at this size. The round prints the share of windows searched and the rate of positives beside the pilot's, which tells a lookahead that finds less from an allocation that went stale on the new network.
- **Step zero at line 2 does not show nothing was learned.** The rule serves the earliest checkpoint within one error of the best, and step zero can be that one beside a small real G.
- **Line 5 is not equivalence.** A read just under t = 1 on 10,000 pairs has a 95% interval that reaches about +1.0pp at the pilot's errors (0.35pp), so a gain the size of the first step's is not excluded by it.
- **The pooled first-step read keeps some of the pilot's optimism.** Its pilot half is the dose chosen as the better of two. The new bases alone are the clean read.
- **The two lifts do not isolate the threshold.** The refit threshold searches 0.421 of windows where the pilot searched 0.431, and its positives are `iter-405`'s. A difference between the lifts is not a measure of shrinkage.

## The result (12-15)

**Line 5: the second step does not add at this size.** `la-R2` minus `la-T05` reads −0.27 ± 0.37pp on 9,995 pairs (t −0.73; ± 0.38 by matchup; 95% interval −0.99 to +0.45pp). The figures are the [packet](../generated/arms/v2-lookahead-round2.md)'s, and the strict close passes; the round is not one of the close report's evidence arms, so that close pins each read's identity and does not rebuild the stages' binding as the pilot's does. The chain ran from the generation to the lines without a hand, and no doubling plays.

| Read | Figure | Line |
|---|---|---|
| Lookahead's lift on `la-T05` (line 1) | +1.62 ± 0.53pp on 4,998 pairs (t +3.08) | confirmed; the pilot's on `iter-405` read +1.72 ± 0.53pp |
| The allocation's recall at tau 0.0128 | 0.909 ± 0.010, with 0.487 of 225,128 candidate windows searched | no line; the pilot's read 0.908 ± 0.010 at 0.01855 on 0.492 of its windows |
| The fit (line 2) | step 2,500 at rate 1e-5, G +0.00250 ± 0.00030 | a dose is served (`la-R2`); the pilot's G read +0.00340 ± 0.00035 at step 2,000 |
| The shakedown (line 3) | 4 capped and 0 crashed of 500, first-attempt veto 1.68%, pass rate +0.22 points from the teacher's | go |
| `la-R2` minus `la-T05` (lines 4 to 6) | −0.27 ± 0.37pp on 9,995 pairs (t −0.73) | line 5 |
| `la-R2` minus `iter-405` | +0.15 ± 0.43pp on 9,995 pairs (t +0.35) | beside; decides nothing |
| `la-T05` minus `iter-405`, the new bases | +0.42 ± 0.38pp on 9,996 pairs (t +1.11; ± 0.33 by matchup) | beside; decides nothing |
| `la-T05` minus `iter-405`, four bases | +0.78 ± 0.27pp on 19,993 pairs (t +2.90; ± 0.24 by matchup) | beside; decides nothing |

**What the figures bear.**

- **A second gain the size of the pilot's first reading is outside the interval, and a smaller one is not.** The interval's top is +0.45pp. The pilot read the first step at +1.13pp, and the new bases read it at +0.42pp. Line 5 is not equivalence, as the limits above say.
- **The first step's gain is smaller on its replication.** The new bases alone read +0.42 ± 0.38pp (95% interval −0.32 to +1.16pp), which is not at t = 2 by itself. The four bases read +0.18, +2.08, +0.90 and −0.06pp and pool to +0.78 ± 0.27pp (95% interval +0.25 to +1.30pp), and that figure keeps the pilot's choice of the better of two doses. These are two point estimates with different selection, not a range; +0.4 to +0.8pp is a planning figure with real uncertainty outside it, on one generated dataset, one fit seed and one opponent.
- **Lookahead still lifts the first step's network.** Its lift on `la-T05` reads +1.62 ± 0.53pp, beside +1.72 ± 0.53pp on `iter-405`. Their difference is −0.10 ± 0.75pp across different matchups and thresholds, so whether the lift is unchanged or half gone is not resolved. The second fit still moved the ranking (G is 8 errors from zero), and no net strength gain was detected at this size.
- **Games left out.** Two of `la-R2`'s 10,000 strength games were skipped (each killed its worker twice), and none of the other two networks' on these bases. `la-T05` won both of those games, so restoring them could move the deciding read only down, to about −0.29pp. Eight strength games were recorded as crashes, each a `StackOverflowError` (3 of `iter-405`'s, 3 of `la-T05`'s, 2 of `la-R2`'s), and one server of each network logged one model error with a fallback (`assignCombatDamage: nothing to decide`). Each generation arm skipped one game. Both reviewers trace all eight skips of the pilot and this round to one deck, `dc-863109`, dying of heap exhaustion (`O-090`). Bounds on every excluded pair keep the deciding read inside −0.31 to −0.24pp.

**What follows.** The agreed meaning of this line is that the engine arm of `O-011` is designed with a value refresh between rounds, or as a single step after another source, and that the choice is talked over before `O-011` is written. The registry carries it on `O-011`.

**Two reviews of the close (12-15)** reproduce every figure from the workers' files and say the close stands and nothing more should run on `iter-405` ([Astra](../ops/gpt-la-round2-close-review-2026-12-15.md), [Neon](../ops/neon-la-round2-close-review-2026-12-15.md)). Their corrections are in the bullets above. Three findings bear on what comes next.

- **A second step under an unchanged value is a sharper first step, not a second round.** With the value head near unmoved (correlation 0.999), tilting twice toward the same values is the first tilt at half the temperature. Both reviewers measured it: `la-R2` improves the ranking statistic on the pilot's own development fold as much as on the round's. So this round does not speak to a loop that refreshes its value.
- **Most of what lookahead does at play is not absorbed.** The fitted networks reproduce about a fifth of the target's changes of top option where the search fired.
- **M13's control was not a lookahead-distillation loop.** It trained on outcomes with a 5% share of acted-pick distillation, and its soft-target arm never ran ([ADR-0139](../decisions/ADR-0139-m13-closeout.md), decision 4). Its search-off comparison is a cost warning (2.7 times the box time an iteration) and weak evidence about a refreshed loop. Both reviewers say the evidence does not pick the single step over the loop, and both keep the engine in the first-source comparison of `O-011`.

## Cost

| Stage | Box hours |
|---|---|
| The games (5,000 searched, 5,000 plain) | about 4.6 |
| The fit and its eight checkpoint reads | about 0.5 |
| The shakedown | about 0.4 |
| The strength read (three networks, two bases) | about 6 |
| Total | about 11.5, one long night |

A stop at line 1 costs about 4.6.

## What has to be built

The pilot's drivers name `iter-405`, the pilot's arm file, its two doses and its seed bases in their code. The build makes those the arm file's to say, so the same generation, fit handoff and shakedown run for this round under its own arm file (`docs/data/arms/v2-lookahead-round2.yaml`) and its own directory (`data/runs/lookahead-round2/`). The strength read is a new, shorter driver: three arms on two bases, paired by the pilot's pairing code, and closed by the ordinary close report. One chain runs the four stages in order and stops at each line, so the round can play through a night unattended. The pilot's own files and its closed arm are not changed by a rerun of anything. The build is reviewed before it lands, as the pilot's was.
