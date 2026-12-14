# A second review of the lookahead pilot's loss, trainer and evaluator (2026-12-13)

**Doc status:** historical · a review by a fresh Claude subagent with no part in the build, filed as received below the rule; the check table above it is the supervising session's.

Astra was given the brief `data/runs/gpt-2026-12-13-la-train/brief.md` and stopped at its usage limit after four minutes with no report. So that the trainer path still had two independent reads, the same brief went to a fresh Claude subagent, told not to open any other review of this code. It is a reviewer of the same family as the builder, which is a weaker independence than Astra's; the report is filed with that said. It ran 15:42 to 16:00. [Neon's review](neon-la-train-review-2026-12-13.md) answers the same brief.

## What this session checked

This session read the report and sent each defect to the helper as a fix. It recomputed nothing.

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | The loader hook does not fit the data module; the development iterator never ends and a capped read repeats windows. | Neon found the same. | **Agreed.** Fix 1. |
| 2 | The trainer ignores `choice_on`, the key that marks forced asks and veto retries as carrying no choice loss. | The key was added to the data path after the trainer was written, at this session's instruction. | **Agreed.** Fix 2. |
| 3 | The placebo cannot fail a dose: eight seeds gave a mean of −0.0003 against G = +0.0043 ± 0.0012. The report asks for a ruling. | Neon found the same. The plan defines the placebo as the same tilt with shuffled values, which is a fit. | **Agreed**, and no ruling is needed: the placebo fit is what the plan says. Fix 3. |
| 4 | A limit is a bare mean with no count or error. X is 2 of 1,920 windows in a sample, and read 0.074 to 0.389 nats in two smokes against a limit of 0.025. | Not recomputed. | **Agreed.** Fix 4: counts and clustered errors beside each limit. The X limit is calibrated in Phase 0 with its count in view; this goes to the user with the frozen limits. |
| 5 | The void fallback holds about 15% of the teacher's mass, mostly lands. | Neon found the same. | **Agreed.** Fix 5. |
| 6 | The identity rests on torch's kernel choice and is checked only by a script. | Read the helper's account of the two causes. | **Agreed.** Fix 6: every fit asserts it on its first batch. |
| — | The surrogate's gradient matches the ordinary divergence's at cosine 1.000000000; with the tilt on at step zero the gradient at untilted rows and at every other head is exactly zero. | Not recomputed. | Taken as the reviewer's measurements. |
| — | G can be positive without the student learning lookahead's preferences: a kind-level shift, a reorder beneath a top outside S, a checkpoint picked from about 24 on one fold. | — | The first is what the placebo fit does not catch either; it is named in the plan's reading of G when Phase 0 reports. |

---

# Review: the lookahead pilot's loss, trainer and evaluator (worktree `agent-a5ba6d070f0a11437`)

**Verdict: land after named fixes.** The loss, the freeze, the identity and the checkpoint are right, and I reproduced each of the helper's claims that fits under the GPU cap. The defects are in the evaluator and at the seam with the data helper: the `--loader` hook does not match the data module, the new `choice_on` key is ignored, and the placebo cannot fail. Nothing needs rework. I wrote nothing in either worktree; scratch is in the session scratchpad.

Paths: `LD` = `anvil/training/lookahead_distill.py`, `LL` = `anvil/training/lookahead_loss.py`, `DATA` = the data worktree's `anvil/training/lookahead_data.py`, which was still being edited (read as of 15:58).

## Defects, in order of importance

1. **The loader hook does not fit the data module** (read). `LD:7` names `lookahead_data:batches`, which does not exist. `LD:749-756` calls the factory with `cfg=`, `abilities=`, `batch=`; `lookahead_batches` (`DATA:895-910`) needs `runs, stores, embed_stem, abil_stem, surface_tasks` and passes unknown keywords to `LookaheadBatches`, which rejects them. Its iterator never ends (`DATA:886-892`), so `--eval-only` on `dev` (`LD:583`) never returns without `--eval-batches`, and with it reads a shuffled sample that repeats windows across passes. That is not the plan's fixed population and it understates the errors. Fix: an adapter, with a finite, unshuffled single pass over the development fold.

2. **`choice_on` is ignored** (read). The data helper keeps answered forced asks and veto retries as examples with `choice_on` false (`DATA:48, 321-327, 699`). `LL:221-222` anchors the choice on every untilted priority window, and `LD:616, 625` counts them in `choose` and pass movement. The plan keeps these out of the priority examples. Fix: mask the choice by `choice_on` when the key is present, in the loss and the evaluator.

3. **The placebo cannot fail a dose** (recomputed). `LD:586-590, 654-655, 672-673` re-scores the same student against values permuted within S. Its expectation is zero for any student, since two permuted values are exchangeable.
   - Mine: eight seeds gave a mean of −0.0003 (range −0.0011 to +0.0005) against G = +0.0043 ± 0.0012 on a synthetic-tilt fit.
   - The helper's smoke: −0.0002 ± 0.0006 against +0.0029 ± 0.0006.
   - So "G does not exceed the placebo's" adds only a second noise draw. The plan's placebo is "the same tilt with the values shuffled", which is a target and so a fit, scored on the true values.
   - Fix: a trainer option that permutes `tilt_v` within S per window before `attach_tilt`, at one more disposable fit per dose. Otherwise the user strikes the criterion. This needs a ruling.

4. **Limits on rare factors are a bare mean** (recomputed and read). `check_limits` (`LD:527-542`) has no count or error.
   - X is 2 of 1,920 windows in my sample, and the teacher's X logits span 25 to 27, so small trunk drift gives large divergence.
   - The helper's 600-step smoke read `x` at 0.389 nats on 20 choices against the 0.025 limit; my 120-step one read 0.074.
   - As built, `x` may drop both doses whatever the tilt does. A factor with no development windows passes silently.
   - Fix: print n and the clustered error beside each limit, list unexercised factors, and calibrate `x` in Phase 0 (or over-sample its windows).

5. **The void fallback is not a fair stand-in** (recomputed). "Candidates outside S" (`LD:647-650`) holds about 15% of the teacher's mass on the 12-05 rows, mostly lands. Both smokes read a rise of 0.006 against the 0.001 limit (`LD:539`). The data module now supplies `tilt_void`, so the fallback should be reported without a verdict.

6. **The identity rests on a torch heuristic and is checked only by a script** (recomputed). Fix: a guard in `fit` (`LD:408-416`) that on the first batch asserts bitwise-equal outputs and `gnorm_anchor == 0`, so every fit proves it after a box update.

## Preferences

- Report G on windows where each net's overall top is in S, and that share for each net (`LD:634-640`). Greedy play realises only those; the teacher's top is outside S on about 20% (the plan reviews' figure).
- Write per-matchup sums to the JSON so the selection rule can pair checkpoints; no selector is built.
- The checkpoint keeps the carry's tensors and the server still advertises `anvil.value` (`server.py:469-483, 1703`). Record `no_carry` in the config (`LD:264-270`).
- `metrics.jsonl` is opened for append (`LD:401`).
- `git status --untracked-files=no` (`LD:247`) reads these files as clean until they are tracked.
- `ANCHORED` lists `surf_scry` and `surf_name`, which the checkpoint does not serve.

## The seven questions

**1. The loss.** Sound.
- The surrogate (`LL:113-120`) gives softmax minus target, or sigmoid minus sigmoid, at each logit, weighted 1/B per window with a window's factors summed (read).
- On a real batch with a perturbed student its gradient matches the ordinary divergence's at cosine 1.000000000, both norms 0.02913 (recomputed). The tiny-net test covers all factors (ran, 23 tests pass).
- With a tilt on, the tilted rows' gradient equals (p − y)/B to 4e-10 (recomputed).
- Nothing is double-counted: `choose` and `tilt` are disjoint, and `choose_act` and `tilt_teacher` are read-outs.
- The 19 factors are what `iter-405` serves; payment is not served, as there is no `pay_fit` (read). All 19 gave a nonzero gradient in 509 batches of 48 on four other stores (recomputed).
- Closed candidates are safe: y is forced to zero, the float64 softmax of −1e9 is exactly zero, and the closed logit is replaced by a constant (`LL:119, 191`) (read; closed mass exactly zero on 362 tilted windows, recomputed).

**2. The identity.** It holds.
- Rerun at 60 steps, batch 48, lr 3e-5, on `onp405-5` and `v2t405-h1x2:1`: the exact form changed 0 of 261 tensors in fp32 and bf16. The ordinary form moved 208 of 261 by 1.06e-3 and 1.00e-3.
- A teacher with its flags off differs by up to 1.3e-5 on choice logits and 1.4e-4 on defender logits. With determinism off the teacher asked twice differs on 2 of 20 batches by up to 4.3e-6, and on 0 of 20 with it on.
- The test's 200 steps are 200 batches at one unchanged state. It does not cover the real loader's batches or a later torch build, hence defect 6.
- The flags on the teacher are acceptable: after 120 steps it had no gradient and no changed tensor (recomputed).
- Deterministic mode changes summation order only (inferred). The fit is still not bit-reproducible, since attention's backward has no deterministic kernel.
- With the tilt on at step zero, the gradient at untilted rows' choice logits and at every other head's logits is exactly zero (recomputed).

**3. Frozen and flowing.** Correct.
- After 120 synthetic-tilt steps the unmoved tensors were the three frozen groups, every carry, plan, schedule, option-scorer and payment tensor, and two heads with no windows (recomputed). Nothing unserved trains.
- Value moved by 0.010 mean absolute and allocation by 0.023 to 0.033 against τ = 0.01855, so dropping the fit is right. Neither is read by a network served alone.

**4. The trainer.**
- Weights only, fresh AdamW at decay zero, linear 150-step warm-up then constant (read).
- Clip 1.0 is the helper's choice (`LD:425`); the plan is silent, and my batch-48 smoke clipped most steps.
- Under bf16 autocast the choice logits are float32 and every other head is bf16 (recomputed).
- A step-zero checkpoint through `ModelBackend` with no carry gave identical answers on 295 asks of 15 kinds from both seats, bitwise-equal outputs under determinism, no `alloc_fit`, and the merged table named (recomputed).
- `attach_tilt`'s call fits: the helper's `tilt_batch` behind the trainer's call matched the trainer's own form exactly and the loss accepted every target (recomputed on the earlier version; the revision masks closed candidates itself, read). The extra keys pass through.
- What does not fit is defects 1 and 2.

**5. The evaluator.** G, its splits, mass on S, pass movement in each direction and the clustered error are as the plan defines them (read; the tests' hand cases pass). What is wrong is the placebo, the void fallback and the bare limits. G can be positive without the student learning lookahead's preferences if:
- it learns a kind-level shift, such as lands over pass, which no within-window shuffle detects;
- it reorders S beneath a top that lies outside S;
- the checkpoint is picked from about 24 on one fold;
- the development sample repeats windows (defect 1).

**6. Tests.** They establish the zero gradient, the masks, the surrogate's gradient, the freeze, the checkpoint format and the evaluator's arithmetic, all on a tiny CPU net. They miss the seam and the tilt-on case. Cheapest additions:
- a signature test of the factory;
- a finite-dev-pass test;
- `choice_on` masking;
- the tilt-on step-zero zero (my probe is ten lines);
- a placebo-fit test.

**7.** Land after fixes 1 to 4. Fixes 5 and 6 are small and worth taking with them.

## Not checked

- Throughput and memory at batch 256, and the fp32 out-of-memory claim (GPU cap).
- The live round trip through the wire.
- The real loader end to end.
- Torch's matmul internals; that claim is inferred from the measured gaps.
- Any play.
