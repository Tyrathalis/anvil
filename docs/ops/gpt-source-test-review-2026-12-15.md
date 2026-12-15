# Astra's review of the source test's draft (2026-12-15)

Brief: `data/runs/gpt-2026-12-15-source-test/brief.md`. The commit reviewed is `e67c032`. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Lines 5 and 6 can fire together, and line 6 names no action for a second-round t from 1 to under 2 | Read of the draft's lines | Holds. Neon finds the same apart from Astra |
| The draft pays for the outcome arm's second block and no line reads it | Read of line 6 | Holds. Neon finds the same |
| A source can be preferred without having improved on the start | Read of line 3 ("not below the start") | Holds |
| The plain generation takes 1.02 of the round's 4.94 hours | The round's `run.log` figures in the draft (3.3, 1.0, 0.6) | Agrees |
| `selfplay.py --wall-hours` stops between iterations | `selfplay.py` lines 21 and 2792 | Holds |
| The pilot's fit refuses a scorer architecture, a served payment and a nonzero ability projection; the scorer returns a zero allocation | `lookahead_distill.py` 169 to 193; `scorer.py` 681 to 684 | Holds |
| `rl.py` trains on clipped V-trace, and an explicit GAE λ exists only as a gradient probe | `rl.py` 310, 1375, 2430 to 2467 | Holds. The draft's "policy gradient at λ of 0.97 or more" names a recipe that is not built |
| "Cheaper" is defined at registration as forward calls per game | `standing-rules.md` line 60 | Holds |
| The shakedown's four stops (ten capped, 3.5% veto, any crash, a pass rate 2 points off) | The pilot's plan, line 83 | Holds |
| 17 crashes and skips in 60,000 strength games | The two packets' skip lists and crash sections (Neon counts 21 in 80,000 with the generations) | Agrees |
| Averaging two doses within a game gives 0.353pp against the start where stacking gives 0.277pp | Not recomputed by the session; Neon reads the same two figures apart from Astra | Taken from the two reviews |
| The firing frequencies of the lines under six assumed worlds | Not recomputed; Neon's own simulation under other assumptions gives the same ordering (unresolved in most worlds, the second block called in most) | Taken as illustrative, as the report says |
| The value refit would use games the fitted policy never played | Read of the draft's engine row | Holds. Neon finds the same |
| Two wording corrections (the half temperature; the fifth absorbed) | Read | Made in the draft |
| The design: change before freezing; a first comparison of about 28 hours at the supervised endpoint with two fits a source, and a continuation test justified apart | A recommendation | Beside Neon's, which differs on whether the test runs before the main run; for the user |

---

**[I] Change the design before freezing the lines.** Keep the supervised endpoint, two independent fits per source, engine-first testing order and critic exclusion. The first comparison is worth doing as a choice between two executable training recipes. The draft can, however, prefer a source that has not demonstrably improved, declare a plateau while preferring a source, and build an engine loop even when continuing outcome training wins. Its default will decide many plausible comparisons. I recommend a roughly **28-hour first comparison**, at historical prices before calibration and value work, with a separately justified continuation test. I withdraw my earlier recommendation to extend both arms automatically on a near miss.

[R] Read from the repository or run artifacts. [C] Independently recomputed, including calculations under stated assumptions. [I] Inference or recommendation. Errors below are one standard error in percentage points unless indicated.

## Changes before freezing

The quotations are from `docs/design/v2-source-test.md` at `e67c032`.

1. **Define the comparison.** [R] “From the same starting weights and for the same box hours, which source leaves the network alone stronger?”

   [I] Replace with “Which registered training recipe produces the greater network-alone gain against the plain heuristic in one equal-time block from the supervised endpoint? The comparison includes each recipe’s coverage, update frequency and data requirements. It does not isolate the information in its labels.”

   [R] The engine improves priority choices once. Outcome can improve every decision through repeated updates. M13’s search-off recipe also used sampled play, mixed opponents, replay and a rejection penalty. The pilot used greedy play against the heuristic. [I] Pin the opponent and deck distributions, sampling, replay, penalty, update schedule and checkpoint rule. Prefer common generation populations wherever compatible. Training against the evaluation opponent exclusively could favour engine.

2. **Qualify the start.** [R] “Whether that network is still improving is read by the test itself (line 5).”

   [I] Replace with “Start at the registered supervised endpoint after validating its served policy, rollout-calibrated value and allocation on the new pin. Record its learning curve and the short outcome probe’s movement and stability. This is the source-choice checkpoint whether or not it is climbing.”

   [R] The scorer pilot matched the teacher’s value by imitation and finished −0.69 ± 0.67pp behind its matched policy reference. M13 found no detectable mean trunk gradient at 405. [I] Imitation permits both experiments, provided the leaf works. It establishes neither search quality nor remaining outcome gradient. An earlier checkpoint measures recovery from incomplete imitation. A plateau at the chosen start makes this a local finishing comparison and leaves the climbing question open.

3. **Make equal time real.** [R] “The plain generation is in the engine's budget, because without the lift a null engine result cannot be told from a value head too weak to search with.”

   [I] Replace with “Charge each arm for the production work required to deliver its endpoint. Price the matched plain control separately as research overhead unless its games are required for the production value update. Register the clock, permitted overrun, final complete update, resume accounting and treatment of unused time.”

   [C] The diagnostic takes 1.02 hours of 4.94. Including it effectively grants outcome another two historical iterations. [R] `selfplay.py` stops between iterations. [I] Calibration alone cannot equalize actual wall times. A lift also cannot distinguish weak values from poor allocation, coverage or execution.

4. **Register two viable recipes.** [R] “The regularisers (the anchor to the starting checkpoint, the entropy bonus) are the same in every arm.”

   [I] Replace with “Before the comparison, give both recipes the same limited calibration opportunity on separate data. Pin the loss reductions, anchor population and reference, entropy rule, learning rates, gradient routing, drift limits and endpoint selection. Report realized divergence, entropy and movement by surface. Re-anchor both at their own block start.”

   [R] The pilot averages over windows, anchors every other factor, and selects the earliest eligible checkpoint within one error of best development G. `rl.py:2494–2512` uses signed trajectory-normalized advantages and an entropy hinge. Its value anchor is a different mechanism. [I] A strong fixed policy anchor can disproportionately constrain repeated outcome updates. Engine enjoys previous dose selection and development checkpoint selection. Its inherited temperature, rate and limits may also handicap it on the new scorer. Neither recipe has earned its v2 settings. Calibrate stability and learnability without selecting on strength seeds. Keep value and allocation gradients detached in both arms unless deliberately testing shared shaping.

5. **Replace line 1.** [R] “A stop removes that seed's endpoint and is reported.”

   [I] Replace with “A failed shakedown, invalid fit or missing endpoint suspends the comparison. Preserve the evidence. Repair infrastructure failures and resume under the registered protocol. A genuine recipe failure is reported as such. No preference is declared from surviving seeds alone. Step zero is a recorded failure to produce a changed endpoint.”

   [I] Calibrate the four stops on v2 before registration. A legitimate change in pass frequency could otherwise disqualify one source for learning.

6. **Replace line 2.** [R] “The engine is read as not usable at this point of the climb.”

   [I] Replace with “If both lifts are below t = 1, record unconfirmed search lift. Inspect recall, search share, margin prevalence, option coverage and rollout agreement. Defer engine if this is a pre-fit economy gate. Once endpoints exist, their strength comparison takes precedence. A split lift is reported and both fits proceed.”

7. **Replace lines 3–5 together.** [R] “The engine's endpoints are not below the start.” “The outcome is preferred on the converse.” “The first rung's end is a plateau for this block size.”

   [I] Replace with the following ordered rules. Write \(S\) for start, \(E,O\) for the endpoints and \(D=E-O\). Fix the pairing of training repetitions before launch.

   | Priority | Proposed action [I] |
   |---|---|
   | 1 | If neither pooled gain over S reaches t = 1, report no improvement detected at this budget. Retain S and discuss the evidence before continuing. |
   | 2 | Prefer E if pooled D ≥ 2 SE, both paired differences are positive, both E gains are nonnegative and pooled E−S ≥ 2 SE. Apply the symmetric rule to O. |
   | 3 | Otherwise report unresolved, including split signs and exact ties. Provisionally continue the cheaper viable recipe only if its pooled gain reaches t = 1 and neither repetition regresses. Otherwise retain S for review. |
   | 4 | Invalid or zero-variance statistics receive an explicit disposition. Identical scores give no preference. Never interpret a missing statistic as a pass. |

   [I] The added gain requirement is a deliberate tightening of the agreed preference rule. It prevents winning by standing still while the competitor deteriorates. The t = 1 line is a triage threshold. It cannot diagnose a plateau.

8. **Define pooling and cheaper.** [R] “Each line is on a t with errors by game.” “The outcome is then taken provisionally as the cheaper arm.”

   [I] Replace with “Average the two paired contrasts within each shared evaluation game before computing the game error. Report each repetition, base, mirrored-seed and matchup-clustered errors, and sensitivity to training variance. Register cheaper as fewer generation forward evaluations per game, measured under the production recipes.”

   [R] That definition is explicit in `standing-rules.md` and ADR-0115. [C] Round two’s GPU batch counters give approximately 1,025 versus 299 inference requests per scheduled searched and plain game. [I] Outcome probably wins this measure. Block costs are equal by construction. Engineering cost, recurring maintenance and training throughput are separate quantities. The canonical loop already requires much of the engine build.

9. **Replace line 6.** [R] “The second block ... runs when the engine is preferred, or when engine minus outcome is above t = −1.” “If it adds, the engine source is built as a loop.”

   [I] Replace with “After an engine preference, compare another refreshed engine round with equal-time outcome training from the same first engine endpoints. Require a demonstrated engine increment and a comparative preference under the preceding rules before adopting repeated engine rounds. Otherwise retain the first step and record the continuation result as adverse, unresolved or undetected. A near miss funds a separate two-block comparison only if a registered cumulative win would reverse the source choice.”

   [I] For that latter question compare \(E_2-O_2\) from the original branches and report \((E_2-E_1)-(O_2-O_1)\). The draft pays for \(O_2\) without using it. Use fresh evaluation bases for the conditional increment, replaying first endpoints, to avoid selection on their first measurements.

10. **Specify the refresh.** [R] “The value head and the allocation threshold are then refitted on the generation's games.”

    [I] Replace with “Name the policy whose continuation value is estimated. Obtain fresh post-fit games or validate the off-policy correction against independent rollout truth. Audit calibration, ranking and changed option margins before round two. Re-estimate population-weighted allocation recall and tau with an exploration floor. A failed refresh leaves the loop question open.”

    [I] The 10,000 games come from the old plain and searched behaviours, on 5,000 matched seeds. Neither played the fitted policy. A refit is a plausible approximate update, with unknown adequacy. A null after a verified refresh informs this particular two-round recipe. It cannot settle longer loops or cadence.

## Numerical audit and likely decisions

[C] I streamed the merged game records, pairing by base, seat, seed and matchup and applying the recorded scoring convention.

| Comparison | Pairs | Δ | SE game | SE matchup |
|---|---:|---:|---:|---:|
| Pilot lift | 4,998 | +1.721 | .535 | .535 |
| Round-two lift | 4,998 | +1.621 | .526 | .531 |
| T05−405, pilot | 9,997 | +1.130 | .376 | .402 |
| T05−405, fresh | 9,996 | +.420 | .379 | .329 |
| T05−405, pooled | 19,993 | +.775 | .267 | .244 |
| R2−T05 | 9,995 | −.270 | .368 | .380 |
| R2−405 | 9,995 | +.150 | .426 | .430 |
| M13 control2 063−064 | 4,996 | +2.062 | .643 | .625 |

[C] Five hundred random subsamples of the four-base differences give mean SEs of .755, .534 and .378 at 2,500, 5,000 and 10,000 games. The pilot doses’ gains share correlation .628. Averaging them within game gives .353 SE against start, versus .277 from stacking. Neither example measures independent v2 training variance.

| Draft line | Resolution and behaviour [C/I] |
|---|---|
| 1 | 500 games. ≥10 caps, ≥3.5% veto, any crash/skip, or absolute pass shift >2pp. Three fitted shakedowns passed [R]. Across 60,000 strength games I count 17 crashes/skips [C], implying roughly 13% risk per 500 under independent historical rates. Shared failures make the four-endpoint risk uncertain. |
| 2 | About .53pp per seed. Both below threshold occurs about 71%, 27%, or .04% of the time for true lifts of zero, .5 or 1.62pp respectively, assuming independent normal errors. |
| 3–4 | Roughly .52–.61pp observed separation under independent .37–.43 errors. About .9pp true separation for 80% preference probability in the example below. Discordant signs prevent preference. |
| 5 | Roughly .27–.36pp pooled against start, depending on covariance. A gain just below the boundary can still have a 95% upper limit near 1pp. Both negative and both slightly positive qualify. |
| 6 | Calls above approximately −.30pp. An increment around .52pp reaches t = 2 under independent historical errors. Under t = 1 includes gains below .26pp. The entire interval from t = 1 through less than 2 and seed disagreement lack actions. |

[C] **Illustrative firing frequencies** from 500,000 Gaussian draws per scenario. I assumed .38pp individual gain SE, .43pp direct difference SE, a common reference component, independent remaining errors, both preferred endpoints nonnegative, and successful lines 1–2. Columns overlap as the draft permits.

| True E / O gain | Fit SD per arm | E preferred | O preferred | Unresolved | Line 5 | Line 6 |
|---|---:|---:|---:|---:|---:|---:|
| 0 / 0 | 0 | 2% | 2% | 97% | 75% | 84% |
| .42 / 0 | 0 | 24% | <1% | 76% | 35% | 99% |
| .78 / 0 | 0 | 70% | <1% | 30% | 7% | 100% |
| .60 / .60 | 0 | 2% | 2% | 96% | 8% | 84% |
| .42 / 1.00 | .30 | <1% | 45% | 55% | 2% | 26% |
| .60 / .60 | .77 | 16% | 16% | 68% | 12% | 64% |

[C] Four M13 iteration-64 variants on 4,994 common games have observed SD .877pp. Subtracting estimated game-noise variance leaves an exploratory .771pp SD. [I] This is a stress case from related retrains, not a v2 variance estimate. The pilot replication re-evaluated identical weights.

[I] Thus t = 2 plus sign agreement is defensible for development with explicit uncertainty. It is weak recipe evidence. The −1 gate is particularly poor value. [C] At equal zero gains, lines 5 and 6 fire together 65% of the time. At equal positive gains the draft frequently defaults to outcome and still buys the extension. A genuine .30pp second increment would itself land below t = 1 about 44% of the time under the optimistic .26pp error. [I] No unconditional forecast is supported by these data.

## Cost and allocation

| Item | Historical box hours [C] |
|---|---:|
| Round-two searched / plain / fit | 3.32 / 1.02 / .61 |
| 500-game shakedown per network | .185 |
| 10,000-game heuristic read per network | 1.90 |
| Pilot 10,000-game head-to-head | 3.07 |
| Pilot 2,000-pair precon comparison | .91 |
| Draft first part including five shakedowns and both side reads | **34.2** |
| Draft second part including four endpoint shakedowns | **28.1** |

[R] Sources are the round-two `run.log`, pilot `gen/run.log`, `reads/run.log` and completion records. [C] The original 32 and 28 arithmetic works with its assumed inputs. M13 budget stops give 84.12/65 = 1.29 and 84.26/178 = .47 hours per iteration including overhead. The quoted 1.20/.44 approximates generation plus training, using the second control for 1.20.

[I] Add calibration, full-path probes, value and allocation work, fresh conditional references, and v2 throughput changes. A refit costing \(r\) hours inside each engine budget adds approximately \(4r\) per four-block comparison after equalization. The first part’s revised 28.2 hours excludes the two side reads and charges the plain controls separately. A fresh six-network continuation comparison costs roughly 28–32 hours before new refresh costs.

| Design [C/I] | First comparison hours* | Difference SE, fit SD 0 / .30 / .77 |
|---|---:|---:|
| One seed × 5k | 12.3 | .61 / .74 / 1.25 |
| Two × 10k | 28.2 | .30 / .43 / .83 |
| Three × 5k | 34.5 | .35 / .43 / .72 |

*Historical prices with separate lift controls, shared reference and shakedowns. Approximate independent-contrast sensitivity.

[I] Keep the agreed two fits. Three become attractive if fit SD exceeds roughly .30pp. One seed is suitable for a safety or gross-failure gate only. Defer the nondeciding side reads to confirmation, where both sources should face held-out decks.

## Build requirements and evidence corrections

[R] Replace “The pilot's generation, fit, shakedown and read drivers, which already take their round from an arm file” with [I] “Port the drivers and prove the complete two-source evidence and resume chain before launch.”

| Evidence [R] | Required change [I] |
|---|---|
| `lookahead_distill.py:163–196` refuses a scorer architecture, served payment and nonzero ability projection. `scorer.py:681–684` supplies zero allocation. | Implement scorer-native anchoring, tilt, limits, allocation training and initial fit records. |
| `rl.py:310–350,2430–2465` implements clipped V-trace. Explicit GAE λ is probe-only. | Specify production λ semantics, signed advantage weights, joint sequence log-probabilities, behaviour probabilities and replay correction. A probability target alone is insufficient. |
| `O-005–009`, `067–068`, `074`, `085` | At the boundary retain stable candidate identity through copies and application, masks, attempted and realized picks, retries, forced windows, full sequence and event records, search values and inclusion probabilities. Prove seat, legality, payability, mode-target and RNG parity. |
| `lookahead_fit_grid.py:192`, `v2_lookahead_round2.sh:141–144`, `paired_arms.py:45–75`, `arm_close_report.py:88,358` | Pass independent fit seeds explicitly. Add multi-fit aggregation without weakening checkpoint identity, exact negative and fractional-score boundaries, and strict stage binding. |
| `O-090` and round-two packet | Pin fleet, serving flags, tag sets, cap/draw contract and fallback handling. Bound all excluded games by arm. Hold any decision that changes under plausible missing-score bounds. |

Two further evidence corrections matter.

- [R] “With the value head unmoved it was the first step at half the temperature.” [I] Replace with “Two exact tilts on common support with identical Q halve the effective temperature. The observed fits approximately sharpened similar preferences.” [R] The trunk, continuations, games and allocation changed.
- [R] “The fit absorbs about a fifth of what the search changes.” [I] Replace with “On fired development windows the fitted steps changed the top option about 21% and 17% of the time.” [R] Those are the earlier review’s measurements. They do not measure transferred winrate or even exact agreement with every override.

**[I] Final recommendation.** Fund the revised first comparison if an engine win genuinely changes the main run’s opening recipe. Starting outcome automatically and adding engine at rung ends would never answer the first-source question. Building a long loop immediately commits before measuring whether its first round competes. The shorter comparison preserves both choices. Freeze its decision logic after these changes, then freeze numerical budgets and v2-specific safety limits after calibration. Leave the canonical loop in the architecture and make each further experiment earn its cost through a named decision.