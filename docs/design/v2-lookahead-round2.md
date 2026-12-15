# The lookahead pilot's second round: does a second step of the same recipe add again?

**Doc status:** living · a follow-up to the [lookahead pilot](v2-lookahead-pilot.md) (registry `O-089`); **a first draft of 2026-12-14. The user agreed that day to run it in the background of the pre-charter work, and to its lines and its shape as written below. It is being built; nothing has run.**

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
