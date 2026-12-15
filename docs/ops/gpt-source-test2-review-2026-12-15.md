# Astra's review of the source test's second draft (2026-12-15)

Brief: `data/runs/gpt-2026-12-15-source-test2/brief.md`. The commit reviewed is `c24be73`. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| The gate's lines 1 and 2 collide: a failed lift makes no fit, which is also a missing endpoint | Read of the second draft | Holds. Neon finds the same. The third draft reads the gate in stage order and makes a failed lift a valid non-pass |
| The gate's pass rates under seven worlds, and those of t = 1 and 0 | Not recomputed; Neon's own simulation of the draft's thresholds gives the same ordering | Taken from the review. The third draft takes Astra's thresholds as its proposal and prints the figures |
| The comparison's ordering works for complete reads; its open case is an engine win without a second round that adds | Read | Holds. The third draft closes it with Astra's rule (the network is taken once and outcome training resumes) |
| Plain games supply no searched margins, so the threshold cannot be refitted on them | `standing-rules.md` lines 67 and 68; `alloc_fit.py`'s docstring | Holds. Neon finds the same |
| The value refit needs a rollout anchor and an acceptance test | `standing-rules.md` line 36; ADR-0118 (0.374 to 0.256) | Holds |
| The cost: 15.12 box hours for the gate, 4.34 on a failed lift, 50.05 for the comparison before the refit, 3.98 for the guard | Arithmetic on the logs' figures; Neon reads the same | Agrees |
| The fired-window counts are 151 of 733 and 122 of 702, with targets changing 529 and 496; the draft's denominator was wrong | Not recomputed by the session | Taken from the review; the sentence is corrected |
| The error under a fit spread of 0.77pp is 0.86 to 0.87pp, not 0.83 | Arithmetic (the root of 0.39 squared plus 0.77 squared is 0.86); Neon finds the same | Holds. Corrected |
| M13's 1.20 against 0.44 hours is generation plus training; the budget stops give 1.29 against 0.47 | Not recomputed | The sentence now says what the figure counts |
| Both outcome fits should clone the main run's whole state | A recommendation; Neon finds the asymmetry (a warm replay window against an empty one) | Taken |

---

**Verdict [I] — Agree the route, but do not freeze the lines yet.** The comparison has a sounder ordering and a meaningful equal-time question. The remaining changes are to separate suspension from failure, rebalance the one-fit gate, define the refresh and its acceptance test, close the engine-win fallback, and register the retry, finishing step and promotion checks. The principal risk is overlooking a useful engine recipe because its first round gains modestly or its second increment is measured imprecisely.

[R] Read in the repository at `c24be73`. [C] Recomputed from streamed records or calculated under stated assumptions. [I] Judgment or proposed wording. Line numbers refer to `docs/design/v2-source-test.md`.

## 1. The gate

[R] Lines 48–50 collide. A lift below 1 deliberately produces no E1, which also satisfies “a missing endpoint suspends the gate.” An invalid read can likewise fall into “does not pass otherwise.” A missing statistic is forbidden a pass but has no unique disposition.

[C] I simulated one million Gaussian draws per world, conditional on valid runs and passing lift. Game SEs were .38pp for E1−G, .50 for O1−G and .51 for E1−O1, implying correlation .399 between the deciding contrasts. Independent fit variation was added before applying the game-error thresholds.

| True gains E1 / O1, pp | Draft pass, fit SD 0 | Draft pass, SD .30 | Draft pass, SD .77 | Proposed ≥1, ≥0, SD .30 |
|---|---:|---:|---:|---:|
| 0 / 0 | 6% | 11% | 23% | 17% |
| .42 / 0 | 34% | 36% | 39% | 46% |
| .78 / 0 | 70% | 65% | 56% | 74% |
| .80 / .80 | 55% | 52% | 46% | 46% |
| .80 / 1.50 | 17% | 23% | 31% | 14% |
| .80 / 2.50 | <1% | 1% | 11% | <1% |
| 1.60 / .50 | 99% | 97% | 81% | 95% |

[C] Separately, at .53pp SE the lift screen passes true lifts of 0, .5, 1 and 1.62pp approximately 16%, 48%, 81% and 98% of the time. Its dependence on the subsequent fit is unknown.

[I] The draft rejects too many modest advantages while buying comparisons surprisingly often during an outcome-led climb. I prefer the last column given the planned retry. This trades six additional purchases per hundred flat worlds for better discrimination elsewhere. No unconditional optimum follows without frequencies and a price for missed gains.

| Replace [R] | With [I] |
|---|---|
| L48–49, “A failed shakedown, an invalid fit or a missing endpoint suspends the gate…” | “Apply validity at each reached stage. A missing required statistic, failed shakedown or invalid fit suspends. Repair infrastructure under the registered protocol. A genuine recipe failure closes without escalation. On 5,000 matched searched/plain pairs, lift t < 1 closes as a valid non-pass before fitting. Later endpoints are then unnecessary. Apply the comparison’s exclusion bounds throughout.” |
| L50, “The gate passes when E1 minus G reads t = 1.5 or more and E1 minus O1 reads t = −0.5 or more.” | “After valid lift and endpoint reads, pass iff E1−G ≥ 1 SE and E1−O1 ≥ 0. Otherwise record a valid non-pass.” |
| L23, “The gate is run once more at the end of the next rung, and one engine round is tried as a finishing step when the main run plateaus…” | “Register the next rung’s checkpoint and the main run’s numerical plateau criterion before gating. After a valid non-pass retry once there, on fresh seeds. If plateau arrives first, skip the retry. At plateau test one engine round against equal-time continuation under the comparison’s two-fit preference and promotion rules. Adopt a winning finish once. Do not infer permission to repeat it.” |

## 2. The comparison

[I] First-applicable ordering works for complete finite reads. Neither gain reaching 1 takes rule 2. A preference excludes its converse. Split rankings, cross-source ties and both gaining without preference reach rule 5 unless rule 2 already applied. A winning fit tying S is allowed. Missing endpoints suspend. The outstanding gap is rule 3’s second branch.

[C] Within-game averaging is correct. The pilot doses give .353pp SE against their common start versus .277 stacked. Strict dominance is permutation invariant. It does not guarantee that both second increments are positive.

[C] At an illustrative .30pp SE, a true second increment of .30, .50 or .80pp clears t = 2 with probability 16%, 37% or 75%, respectively, before fit variation.

[I] Keep 2 for permission to repeat the loop, with agreement on incremental direction. It is too demanding as a condition for using an already winning endpoint.

| Replace [R] | With [I] |
|---|---|
| L58, “A contrast averages a source's two fits within each shared game…” | “Use the same complete game intersection throughout, keyed by base, seat, seed and matchup. Compute each contrast from within-game means. ‘Each above each’ means minimum engine fit score strictly exceeds maximum outcome fit score, reversed for outcome. Bound missing games jointly. Identical score vectors count as ties. Other undefined statistics suspend.” |
| L65–66, “With a second round that adds…” and “What the main run trains on next is talked over; no rule decides it.” | “An engine preference submits E2 to promotion. If approved, continue refreshed rounds only when E2−E1 reaches t = 2 and both corresponding increments are positive. Otherwise use the approved E2 once and resume outcome training. Record the increment as unresolved or negative as measured.” |
| L70, “Before a move to the engine, the engine's better fit plays the outcome's better fit…” | “Select each side’s highest primary score, breaking ties by registered seed order. Play 10,000 mirrored head-to-head games against parity and 2,000 paired held-out precon games against each other’s score. Either engine t ≤ −2 or an invalid guard holds promotion. Continue outcome pending review.” |

[I] Specify which checkpoint resumes after every decision. In particular, rule 2 should hold further spending at S when both continuations deteriorate.

## 3. Refresh and fairness

[R] Standing rules lines 36–38 and 67–68 require rollout anchoring, audit and population-weighted searched margins. ADR-0118 records ranking falling from .374 to .256. Plain games supply no search margins.

[I] Fresh E1 play is a genuine policy-evaluation update. Its adequacy remains empirical. Two rounds answer whether switching **now for one block** earns its cost. They cannot establish sustained returns, isolate refresh’s contribution or establish that another engine round beats outcome training from E1.

| Replace [R] | With [I] |
|---|---|
| L38, “Between rounds the fitted network plays fresh plain games, and the value head and the allocation threshold are refitted on those games and audited against rollout truth.” | “Freeze E1’s policy. Refit value on fresh E1 outcomes with a rollout anchor. Before searching, require registered noninferiority margins for held-out rollout ranking and calibration against the pre-refit head, including current-policy states. Re-derive tau from population-weighted searched margins under the updated network, with a uniform floor, registered recall and coverage limits and a fit record. Failure blocks round two and suspends the comparison. Report refresh failure separately.” |
| L56, “One of the two outcome fits is the main run's own continuation.” | “Clone the complete continuation state, including replay, optimizer and schedules, for both outcome fits. Pin independent future randomness, identical clock exclusions and checkpoint rules. Freeze S and the continuation selected for deployment before strength reads.” |

[I] Own regularisers, equal calibration and an uncharged diagnostic twin are appropriate. Warm outcome replay favours the incumbent legitimately. Heuristic-only engine generation favours engine on the primary read. Register the actual mismatch and limit the conclusion accordingly. Charge necessary search preparation and refresh work to engine. The promotion veto and extra increment requirement deliberately favour staying on outcome.

## 4. Cost, errors and corrections

| Historical item | Recomputed [C] |
|---|---:|
| Search / plain / fit | 3.316 / 1.019 / .609 h |
| 10k read / shakedown | 1.897 / .185 h |
| Full gate / lift stop | 15.12 / 4.34 h |
| Comparison before unpriced refresh work | 50.05 h |
| Head-to-head plus precons | 3.98 h |

[C] The main-run credits of 3.93 and 8.87 hours are reasonable. Each additional refresh hour per engine block adds four hours after matching. [I] Budget calibration, full-path probes, anchor and allocation setup, fresh rollout truth, audit, retries, finishing and any comparison twins separately.

| Replace [R] | Correction |
|---|---|
| L13, “Where the search fired, the fitted steps changed the top option on about 21% and 17% of the windows the target changed it on…” | [C] “On fired development windows, fitted steps changed the top option on 151/733 and 122/702. Targets changed it on 529/733 and 496/702.” The denominators were all fired windows. |
| L14, “1.20 box hours an iteration against 0.44.” | [R/C] “Generation plus fitting took about 1.20 versus .44 hours. The first control and search-off budget stops give 1.29 versus .47 hours per iteration.” |
| L74, “…under which two fits a source read the difference to 0.83pp.” | [C] “At .38–.40pp sampling SE and independent .77pp fit SD, total SE is .86–.87pp.” The .83 used .30 sampling SE. |
| L74, “…so a preference resolves about 0.8pp.” | [C/I] “The sampling threshold is about .8pp. At that true difference the t criterion alone passes about half the time, before the other conditions.” |

[C] I reproduced .368–.426pp for related checkpoints, .504–.526 for selected distinct checkpoints scaled to 10k, and .400 for Neon's four-checkpoint contrast. Subsampling the pooled pilot gave .756/.534/.377 at 2.5k/5k/10k. [I] These support historical planning. The v2 power statement must still measure its own covariance, throughput and incremental SE before launch.