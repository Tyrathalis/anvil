# Neon's review of the source test's draft (2026-12-15)

Brief: `data/runs/neon-2026-12-15-source-test/brief.md`. The commit reviewed is `e67c032`. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| "Both seeds have the same sign" is not defined for two independent fits a source | Read of line 3 | Holds. Astra asks that the pairing be fixed before launch |
| Lines 5 and 6 collide, line 6 has a gap from t = 1 to under 2, and the outcome's second block is unread | Read of the lines | Holds. Astra finds the same |
| The draft's regulariser parity is false against the code (`rl.py` has a value anchor and an entropy hinge and no policy anchor; the lookahead loss anchors every other factor to the teacher and has no entropy term) | `rl.py` 1305 to 1320, 1350, 2512; `lookahead_loss.py` | Holds |
| The status line and the cost section disagree on when the lines freeze | Read (the status line was edited 12-15 and line 51 was not) | Holds. Fixed |
| The head to head cost 3.07 hours, and the shakedowns and the precon read are left out of the 32 hours | Astra reads the same figures from the logs | Agrees. The draft's cost section is corrected |
| Five networks on the same 10,000 games do not pool to 20,000 pairs; the draft's 0.27pp and 0.6pp understate | Astra reads the same 0.353 against 0.277pp | Taken from the two reviews. The draft's size section is corrected |
| Distinct trained checkpoints agree on 72 to 76% of games, for 0.49 to 0.53pp on 10,000 pairs | Not recomputed by the session | Taken from the review |
| Each M13 arm fills an empty replay window over four iterations; a retrain of one iteration read 1.74 ± 0.62pp from the loop's | ADR-0135, lines 34 and 203 | Holds |
| M13's generation mix was half self-play, 40% heuristic and 10% Monte Carlo | `recipe-of-record.md` (`--heur-frac 0.5`, `--mc-frac 0.1`) | Holds |
| A value head refitted on outcomes without the rollout anchor lost ranking (0.374 to 0.256) | ADR-0118 | Holds |
| `paired_arms.py` refuses two runs of one seed base and seat on a side, and its exact t does not handle negative bounds | `paired_arms.py` 72 to 78, 136 to 139 | Holds |
| The registry items it names (`O-024`, `O-066`, `O-072`, `O-073`, `O-079`, `O-086`) | The registry | All exist and say what the report says; `O-079` is the interface's underspecification |
| The end of the first rung is within about 0.7pp of `iter-405` on today's surfaces | `v2-scorer-pilot.md` (−0.69 ± 0.67pp) | Holds for the scorer pilot's student; v2's first rung has not run |
| The firing frequencies under seven assumed worlds | Not recomputed | Taken as illustrative; Astra's table has the same ordering |
| The fit matched 11.7% of the two-roll oracle's G | Not recomputed | Taken from the review |
| The route: start the main run on the outcome, a one-seed engine gate mid-climb, and a refreshed multi-round comparison on a pass | A recommendation that reopens two things the user agreed 12-15 (the start, and two seeds from the first rung) | For the user, beside Astra's |

---

### Verdict

**The design should change; do not freeze these lines as written [I].** Even before pricing v2's slower games, [v2-source-test.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md) has five blocking flaws: (1) its decision lines contain an undefined permutation-dependent sign check (`engine minus outcome` on independent seeds), unresolvable collisions between lines 5 and 6 (firing together in 22%–52% of near-plateau/null worlds), an unnamed `1 ≤ t < 2` gap in line 6, and a 14h Outcome Block 2 that no line reads `[R][C][I]`; (2) its shared-seed error calculation understates sampling SE (claiming `0.27pp` / `0.6pp` resolution where disk-calibrated shared-seed SE is `0.38–0.40pp` / `0.8pp`), while ignoring fit-to-fit variance that drives null false-preference rates to `16%–30%` `[C][I]`; (3) its two arms do not hold regularisers, opponent mix, checkpoint selection, or productive training budget equal (handicapping Engine by 20% for a diagnostic plain twin and claiming regulariser parity that contradicts the codebase) `[R][C][I]`; (4) Block 2's value refit trains on `start`'s generation games rather than Round 1's fitted policy $\pi_1$, so it is not a policy-iteration refresh `[R][I]`; and (5) running 32–60+ `iter-405`-equivalent box hours (realistically ~55–110h on v2 with omitted stages) right after supervised Rung 1—near `iter-405`'s priority plateau—lands "Unresolved" ~73%–79% of the time and burns Block 2 ~72%–88% of the time `[C][I]`. **Recommendation:** start v2's main run on search-off Outcome PG after Rung 1, and replace this upfront shoot-out with a 1-seed mid-climb gate (~13–16h `iter-405`-equiv) that escalates to a true $\pi_k$-refreshed multi-round loop comparison only if one engine round stays competitive per box hour `[I]`.

---

### Changes to [v2-source-test.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md)

If the two-source test structure is kept (changes 1–12 fix the plan text; change 1 also supports the recommended outcome-first gated redesign):

1. **Starting point ([L19](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L19)):**
   - *Replaces:* `The starting point is v2's network at the end of its first rung.` … `Whether that network is still improving is read by the test itself (line 5).`
   - *Wording:* `The starting point is a verified climbing checkpoint of v2's network—either the end of rung 1 after a cheap slope check confirms gain over 10–15 iterations, or an earlier mid-climb checkpoint with a fitted value head and allocation threshold (standing-rules.md:20).`
2. **Regularisers & value training ([L21](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L21)):**
   - *Replaces:* `The value head is trained on each arm's own games in every arm; it is not a policy source. The regularisers (the anchor to the starting checkpoint, the entropy bonus) are the same in every arm.`
   - *Wording:* `Each arm trains the value head on its own policy's games and audits it against a v2 rollout-truth holdout (standing-rules.md:36), with value stop-grad to the trunk matched across arms. Regularisers are arm-native and declared up front: the outcome arm uses its hinge entropy floor without a policy-KL anchor to start; the engine arm uses its teacher-KL anchor and divergence limits without an entropy floor.`
3. **Outcome arm specification ([L25](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L25)):**
   - *Replaces:* `The whole-decision policy gradient at λ of 0.97 or more, search off, generation and training together, for the block's wall time.`
   - *Wording:* `The whole-decision policy gradient at λ ≥ 0.97, search off, on the same opponent mix as the engine arm, with in-loop reads off during the wall budget and exact wall-time accounting. Its endpoint is the weight average of its last five iterations (or last three if under ten iterations), with the same kl_mu rollback guard.`
4. **Engine arm & Block 2 value refresh ([L26](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L26)):**
   - *Replaces:* ``One round. `start` with lookahead plays a searched generation and a plain one; the policy is fitted toward lookahead's values at the pilot's recipe (two rolls on priority options, T 0.05, rate 1e-5, the pilot's limits and checkpoint rule); the value head and the allocation threshold are then refitted on the generation's games. The round's games train no policy gradient.``
   - *Wording:* `One round. The current policy plays 5,000 searched games (no plain twin inside the block); the policy is fitted toward lookahead's values (two rolls on priority options, T 0.05, rate 1e-5, pilot limits/selection); if a second block runs, the value head and allocation threshold are refitted on fresh games played by the fitted policy π₁ (counted in block 2's wall budget), not on start's games. The round's games train no policy gradient.`
5. **Block budget & lift diagnostic ([L29](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L29)):**
   - *Replaces:* `The plain generation is in the engine's budget, because without the lift a null engine result cannot be told from a value head too weak to search with.`
   - *Wording:* `A single 5,000-game plain twin of start runs once outside the block budget as a pre-test lift gate (line 2), so the engine arm's wall budget contains only training work (searched generation, fit, and any value/tau refresh).`
6. **Reads & shared-seed pooling ([L33](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L33)):**
   - *Replaces:* `The starting checkpoint and the four endpoints each play 10,000 games against the plain heuristic on two fresh seed bases, paired on shared seeds. The two sources' first-seed endpoints play a head to head, and the chosen source's endpoint plays held-out precons; both are reported beside and decide nothing.`
   - *Wording:* `Start and all endpoints play 10,000 games against the plain heuristic on two fresh seed bases (or 5,000 games across three seeds per source). Pooled contrasts average endpoints within each shared game i — d_i = mean_k(E_{k,i}) − mean_k(O_{k,i}) — over the N unique games, never concatenating duplicate seeds as 2N pairs. A 10,000-game head-to-head (between each source's median/seed-1 endpoint) and a 2,000-pair precon read are budgeted explicitly and reported beside.`
7. **Line 1 shakedown ([L39](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L39)):**
   - *Replaces:* `1. Shakedown. Every endpoint passes the pilot's four stops before it is read. A stop removes that seed's endpoint and is reported.`
   - *Wording:* `1. Shakedown. Each endpoint runs 500 games against start's seeds. Engine-bug crashes/OOM skips present in start or traced to Forge (O-027, O-090) are logged and do not stop a seed; policy-caused stops (caps ≥ 10 above start's count, model errors > 0, or v2-calibrated veto/pass bounds) disqualify that seed. If one seed of a source stops, the test pauses for a decision before reading; if both stop, that source fails.`
8. **Line 2 lift gate ([L40](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L40)):**
   - *Replaces:* `2. The engine's lift. If lookahead's lift on the starting network is under t = 1 on both seeds' generations, the engine is read as not usable at this point of the climb. The outcome is taken provisionally and the engine is tried again as a single step at a later rung.`
   - *Wording:* `2. The engine's lift (pre-test gate, run once on start before fitting). One 5,000-pair searched-minus-plain read of start must reach t ≥ 1 (or t ≥ 1.5 pooled with a second 5,000-pair tranche if between 1 and 2); otherwise no engine fit or block 2 runs, outcome is taken provisionally, and engine waits for a later rung.`
9. **Lines 3–5 precedence, sign check, and "cheaper" definition ([L41–L43](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L41-L43)):**
   - *Replaces:* Lines 3, 4, and 5 verbatim.
   - *Wording:* `3. No source improved (checked first; blocks lines 4–6). If both sources' pooled game-averaged gains over start read t < 1, stop and re-examine the starting checkpoint or block size before running block 2. 4. Source preference. Engine is preferred when pooled E − O reads t ≥ 2 on the shared-game contrast d_i, min(E_k) > max(O_k) (permutation-invariant dominance), and pooled E − start reads t ≥ 1 with neither seed below start at t < −1. Outcome is preferred under the exact symmetric conditions. Unresolved otherwise; outcome is taken provisionally as the cheaper training source (fewer training forward calls per game and lower build/operational cost, though serve-time cost is identical).`
10. **Line 6 second block ([L44](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L44)):**
    - *Replaces:* Line 6 verbatim.
    - *Wording:* `6. The second block (only if lines 2 and 3 cleared, and engine is preferred or E − O reads t ≥ 0 with E − start ≥ 1 SE). Each arm runs one more equal-time block from its own endpoint; engine refreshes V and tau on π₁'s games inside its budget. Engine is built as a loop only if E₂ − E₁ reads t ≥ 2 (same sign across seeds) AND E₂ is not below O₂ at t < −1; if E₂ − E₁ reads t < 1 or O₂ beats E₂ at t ≥ 2, engine is a single finishing step; if 1 ≤ t < 2 (unclear), report the interval and decide at scoping without a third block.`
11. **Errors, budget, and freeze timing ([L48–L51](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L48-L51)):**
    - *Replaces:* `A paired read of two networks on 10,000 pairs has a standard error of 0.37 to 0.43pp, and the four-base pooled read of 19,993 pairs has 0.27pp. So line 3 resolves a difference of about 0.6pp by sampling error.` … `about 2 hours for the head to head: about 32 box hours beside the calibration.` … `so the calibration reprices this section before the lines are frozen.`
    - *Wording:* `On 10,000 shared pairs, distinct trained recipes have single-pair SE ~0.49–0.53pp and two-seed shared-game contrast SE ~0.38–0.40pp (resolving ~0.8pp by sampling error alone, excluding fit-to-fit variance). First part at iter-405 speeds: ~17–20h blocks, 10h plain reads, 1h lift gate, 1h shakedowns, 3.1h 10k H2H, 0.9h precons (~33–36h plus calibration and start alloc/anchor setup; ~45–60h+ on v2). The lines freeze after review; only the cost table reprices after calibration.`
12. **Prerequisites ([L56, L58](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L56-L58)):**
    - *Replaces:* `The one interface the three sources share: a target over a window's options, with a weight.` and `The pilot's generation, fit, shakedown and read drivers, which already take their round from an arm file.`
    - *Wording:* `A resolved O-079 training-source interface (common decision record with source-specific loss reductions), ScorerNet + complete-surface support in both rl.py and lookahead_distill.py, a v2 rollout-truth value holdout (O-024), a fitted start alloc_head/tau, O-072/O-073/O-086/O-090 readiness, and updated paired_arms.py / arm_close_report.py / lookahead_reads.py supporting multi-seed shared-game contrasts and negative t bounds.`

---

### 1. Does the test answer its question?

**Not fairly as drafted [I].** Several asymmetries come from the test design rather than the sources:

- **20% compute tax on Engine:** Putting a 5,000-game plain generation (`1.02h` in Round 2 `[C]`) inside Engine's `~5.0h` block charges Engine 20% of its budget for a diagnostic read that trains nothing and would never run in production, giving Outcome ~24% more actual training wall time (`~5.0h` vs `~4.0h`) `[R][C][I]`.
- **False regulariser parity:** [v2-source-test.md:21](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L21) claims *"the anchor to the starting checkpoint, the entropy bonus" are the same in every arm* `[R]`. In code, [rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L1305-L1358) has **no policy KL anchor** (only a rollout `--value-anchor`) and a **hinge entropy floor** (`--ent-floor 0.05`), whereas [lookahead_loss.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/lookahead_loss.py#L247-L330) has a **dense teacher-KL anchor** (75% of every batch) and **no entropy term** `[R]`. Adding the pilot's KL anchor to Outcome PG would strangle PG and re-size its step (`standing-rules.md:38`) `[R][I]`.
- **Online loop vs one-shot selected fit:** Outcome runs ~10–12 iterations (`0.424h/iter` no-yield in `m13-nosearch` `[C]`), spends ~4 iterations (34% of the block!) filling an empty replay buffer ([ADR-0135:34](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L34)) `[R]`, overshoots `--wall-hours` by up to one iteration ([selfplay.py:2792](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/selfplay.py#L2792)) `[R]`, and has **no specified endpoint rule** (taking the last checkpoint risks M13's `2–4pp` single-iteration drops `[R]`), whereas Engine selects the best of 8 checkpoints on a dev fold inside hard limits `[R]`.
- **Opponent-mix & surface-scope asymmetry:** Engine generates 100% against the plain heuristic—the exact deciding opponent—while M13 Outcome generated 50% self-play / 40% plain / 10% MC ([recipe-of-record.md:41-42](file:///home/tyrathalis/Everything/Projects/Anvil/docs/generated/recipe-of-record.md#L41-L42)) `[R]`. Conversely, Engine searches priority only and anchors every non-priority surface (including v2 payments) to `start`, whereas Outcome PG updates every surface `[R][I]`.
- **Recipe maturity:** Engine carries `T=0.05, lr=1e-5` and `iter-405` plateau limits to a fresh `ScorerNet`; Outcome's v2 `lr`, `trunk-lr`, `ent-floor`, `value-stopgrad-trunk`, and `replay` are neither tuned nor named `[R][I]`.

### 2. The starting checkpoint

At the end of supervised Rung 1, v2's `ScorerNet` imitates `iter-405` on today's surfaces and the heuristic on new ones ([v2-source-test.md:19](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L19)) `[R]`. That puts today's surfaces—including priority, the **only** surface lookahead tilts—within ~`0.7pp` of `iter-405`'s plateau ([v2-scorer-pilot.md:103](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-scorer-pilot.md#L103)) `[R]`. On `iter-405`, Outcome PG's trunk gradient was `0.3 SE` from zero (`m13-nosearch` moved ~`0.00–0.08pp` per 5h `[R][C]`). Even during `big-run`'s steepest climb from `0.535` (`7pp` weaker than `iter-405`), Segment 1 gained `+4.22pp` in `167h` (`+0.13pp/5h` with search, or `~+0.35–0.50pp/5h` scaled to search-off speed `[R][C]`). On v2's new surfaces (dominated by ~49 payments/game), outcome PG historically had weak signal ([sketch:68](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-value-architecture-sketch.md#L68)) `[R]`. Thus, from Rung 1's end, a single 5h Outcome block plausibly gains only `~0.0–0.5pp`, while Engine gets a front-loaded priority polish (`~0.4–0.8pp`), trapping the test in an underpowered near-plateau regime `[I]`. **Line 5 is not an adequate guard:** as recomputed below, Line 5 (`both < t = 1` vs `start`) fires only **23%** of the time in a near-plateau world (`E +0.6, O +0.2`), **39%** at a true plateau (`E +0.4, O 0.0`), and **62%** even at a complete null (`0, 0`)—and only *after* spending 32h+ `[C][I]`.

### 3. The lines

**Recomputed errors from disk `[C]`:** Line 48 cites `0.37–0.43pp` (10k pairs) and `0.27pp` (19,993 pairs across 4 bases) to claim `~0.6pp` resolution `[R]`. Both numbers fail for `E − O`:
- `0.37–0.43pp` came from `la-T05`/`la-R2` vs `iter-405` (82%–86% identical outcomes) `[C]`. Distinct trained checkpoints on disk (`m13-ns-avg5` vs `m13-ctl2-i063`/`i064`, `v3r-b96k` vs `ns5`/`c63`) agree on **72%–76%** of games, giving a 10k-pair SE of **`0.49–0.53pp`** `[C]`.
- Because all 5 networks play the **same** 10,000 games ([L33](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L33)), pooling two seeds is **not** 20,000 independent pairs. On disk, shared-seed correlations are `r = 0.525–0.628` against a shared reference (`(T05,T025) − 405`: true SE `0.353pp` vs naive `0.277pp`, **1.275×** understatement; `(c63,c64) − 405nc`: `0.446` vs `0.354pp`, **1.259×**) and `r = 0.08–0.22` between distinct checkpoint pairs (`(v3r96,v2r96) − (c63,c64)`: true 10k SE **`0.400pp`** vs naive `0.362pp`, **1.105×**) `[C]`. So Line 3 resolves **`~0.80pp`** by game sampling alone, not `0.6pp` `[C]`.
- **Omitted fit-to-fit variance ($\sigma_{\text{fit}}$):** M13 saw `2.06 ± 0.64pp` between adjacent checkpoints and `1.74 ± 0.62pp` on a 1-iteration seed retrain ([ADR-0135:203](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L203)); the pilot's `+1.13pp` replicated at `+0.42pp` `[R]`. Simulating the calibrated shared-seed covariance (200k MC trials `[C]`): under the null ($\mu_E = \mu_O = +1.0\text{pp}$), Line 3/4's **false-preference rate** rises from **`4.6%`** ($\sigma_{\text{fit}}=0$; `7.8%` with naive 20k SE) to **`15.6%`** at $\sigma_{\text{fit}}=(0.3, 0.5)\text{pp}$ and **`30.0%`** at $(0.5, 1.0)\text{pp}$ (`26.5%` under strict dominance) `[C]`.

| Line | Resolvable Δ (game SE) `[C]` | Seed-disagreement / edge-case flaw `[R][C][I]` |
|---|---|---|
| **1. Shakedown** | 500 games | Removing 1 seed leaves Lines 3–6 undefined. On pin `a56adb3c27`, crash/skip rate is `21/80,000` (`15/37,000` unique seeds) → **`18%–41%` risk** that `crash ≥ 1` kills a 5h seed on a Forge bug (`O-027`/`O-090`) `[C]`. `\|pass_gap\| > 2pp` & `veto ≥ 3.5%` are uncalibrated for Outcome PG and v2 surfaces `[I]`. |
| **2. Lift** | `t=1`: `~0.53pp` (5k) | Only triggers if **both** seeds `< t=1`. If one `< 1` and one `≥ 1`, action is unnamed (fit anyway, or drop 1 seed?) `[R]`. |
| **3–4. Preference / Unresolved** | `t=2`: `~0.80pp` (`0.40pp` shared SE) | **"Both seeds have the same sign" is undefined** for independent seeds $(E_1,E_2)$ vs $(O_1,O_2)$: relabelling $O_1 \leftrightarrow O_2$ flips the verdict in `3%–7%` of runs `[C][I]`. **"Not below start"** is undefined (each endpoint `≥ 0` vs pooled vs `t ≥ -1`). `t=2` by game ignores $\sigma_{\text{fit}}$ `[C]`. |
| **5. Plateau** | `t=1`: `~0.38–0.44pp` vs start | **No precedence over Lines 3, 4, 6.** Fires simultaneously with Line 6 in `22%–52%` of plateau/null worlds (and can collide with Line 3 if Outcome regresses) `[C][I]`. |
| **6. Block 2** | `t=-1`: `~-0.40pp`; `t=2`: `~0.75pp` | First clause (`engine preferred`) is redundant with `t > -1`. **`1 ≤ t < 2` has no rule or action.** Two-seed rule unnamed. **Outcome Block 2 (~14h) is never read by any line** `[R][I]`. |

**Thresholds `[I]`:** `t = 2` with permutation-invariant dominance (`min E > max O`) is defensible only as a development heuristic once computed on the true shared-game contrast $d_i$ and paired with an explicit $\sigma_{\text{fit}}$ caveat; `t = 1` for "under" leaves 95% CIs reaching `+1.2pp` (weak non-improvement screen); `t > -1` for Block 2 is indefensibly wide, triggering 28h across ~85% of the Unresolved band.

### 4. The "unresolved" rule

At serve time, both sources output the same `ScorerNet` with **identical forward calls per game**, so [standing-rules.md:60](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md#L60)'s serve-time definition does not distinguish them `[R][I]`. Outcome *is* genuinely cheaper on **training forward calls per game** (~3.3× faster generation), **build cost** (no search-bridge/alloc/join), and **operational cost** (no search leaks or `tau` drift) `[R][C][I]`—the plan should state that explicitly.

More importantly, **"Unresolved" quietly decides the test in most worlds**, while **Line 6 still triggers 28h in almost all of them** (disk-calibrated simulation, $\sigma_{\text{fit},E}=0.35\text{pp}$, $\sigma_{\text{fit},O}=0.70\text{pp}$, true shared-seed SE `[C]`):

| World (true 1-block gain vs start, pp) `[I]` | L3 (Engine) | L4 (Outcome) | **Unresolved** | L5 (Plateau) | **L6 (Block 2)** | L5 ∩ L6 collision |
|---|---:|---:|---:|---:|---:|---:|
| **W1: Near-plateau Rung 1** (`E +0.6, O +0.2`) | 23.2% | 3.4% | **73.4%** | 23.3% | **88.0%** | 22.3% |
| **W2: True plateau Rung 1** (`E +0.4, O 0.0`) | 20.4% | 3.3% | **76.3%** | 39.1% | **87.8%** | 36.8% |
| **W3: Moderate climb, tie** (`E +0.8, O +0.8`) | 10.6% | 10.9% | **78.5%** | 7.4% | **72.0%** | 6.9% |
| **W4: Climb, Outcome edges** (`E +0.8, O +1.5`) | 1.2% | 41.3% | **57.5%** | 1.6% | **32.8%** | 1.4% |
| **W5: Steep climb, Outcome wins** (`E +0.8, O +2.5`) | 0.0% | 88.5% | 11.5% | 0.0% | 2.8% | 0.0% |
| **W6: Engine clearly wins** (`E +1.6, O +0.5`) | 63.7% | 0.2% | **36.1%** | 0.2% | **98.6%** | 0.2% |
| **W7: Complete flat null** (`E 0.0, O 0.0`) | 6.2% | 8.9% | **84.9%** | 61.7% | **71.9%** | 51.7% |

### 5. The second block

- **Not a loop value refresh:** [v2-source-test.md:26](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L26) refits `value_head` on Round 1's generation games—which were played by **`start` and `start + search`, not by the fitted policy $\pi_1$** `[R]`. A policy-iteration refresh must evaluate $V^{\pi_1}$ on **$\pi_1$'s own games** so $\pi_1$'s exploits get corrected ([sketch:33](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-value-architecture-sketch.md#L33)) `[R][I]`. Furthermore, [ADR-0118](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0118-value-head-drift-under-the-loop.md#L29-L38) proved that refitting `value_head` on ~7,700–10,000 pure-outcome games without rollout anchoring *degrades* state-ranking Spearman (`0.374 → 0.256`), and mixing 5k searched + 5k plain heuristic games biases $V$ toward searched continuations and one opponent `[R][I]`. A Block 2 null therefore speaks scarcely more to a refreshed loop than Round 2's null did `[I]`.
- **Comparator wasted:** Outcome Block 2 *is* the right equal-time comparator for a 2-block loop, yet Line 6 spends ~14h running and reading Outcome Block 2 and **never compares Engine Block 2 against it** `[R][I]`.
- **`t > -1` band burns 28h uselessly:** It fires in **88%** of plateau/near-plateau worlds, **72%** of ties/nulls, and **33%** of worlds where Outcome is `+0.7pp/block` ahead—where a second round is unlikely to overturn Engine's 3.3× generation tax `[C][I]`.

### 6. Size and cost

Recomputed from [lookahead-pilot](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/lookahead-pilot/reads/run.log) and [lookahead-round2](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/lookahead-round2/run.log) `[C]`:

| Component | Plan estimate `[R]` | Disk (`iter-405`) `[C]` | Omitted / v2 risk `[C][I]` |
|---|---:|---:|---|
| 1 Engine round (5k search + 5k plain + fit) | 5.0h | 3.32 + 1.02 + 0.61 = **4.95h** | Value/`tau` refit (~0.3–0.6h) omitted; plain twin (1.02h) should leave block. |
| 5 × 10k plain reads (Part 1) | 10.0h | 5 × 1.89–1.98 = **9.5–9.9h** | `ScorerNet` already +8–10% slower (`2.03h/10k`) on old surfaces alone. |
| Head-to-head | 2.0h | **3.07h** (10k; `ScorerNet` 3.13h) | Game count unnamed in L33; underpriced by `1.1h` at 10k. |
| Shakedowns (5 arms B1, 4 arms B2) | *omitted* | **0.95h** (B1) + **0.75h** (B2) | Missing from both 32h and 28h totals. |
| Held-out precons (2k pairs) | *omitted* | **0.91h** | Named in L33, omitted from 32h total. |
| Calibration + `start` `alloc_head`/anchors | *omitted* | **~5–10h** | Unmeasured: `start` has no fitted `alloc_head`/`tau` or on-policy anchor stores. |
| **Total (`iter-405` → v2 @ 1.3–1.6×)** | **32h + 28h** | **~35h + 29h** (+cal/setup) | Adding ~49 autoregressive payments/game + ability text + event history pushes Part 1+2 + setup to **~85–115h** on v2. |

**Allocation trade-off (`[C]`, calibrated shared-seed model):** Removing the throwaway plain twin (`4.2h/block`, 1h standalone lift gate) and switching to **3 seeds × 5,000 games (`33.2h`)** beats **2 seeds × 10,000 games (`32.0h`)** on total SE whenever $\sigma_{\text{fit}} \ge (0.35, 0.70)\text{pp}$ (`0.674` vs `0.680pp`; at `0.5/1.0pp`: `0.816` vs `0.884pp`) and provides actual seed-variance degrees of freedom (`df = 2`). Better still, a **1-seed gated Stage 0 (`12.4–15.4h`)** cuts cost by >50% when one source leads or `start` is flat `[C][I]`.

### 7. What must exist first

- **Missing from [L55–L58](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-source-test.md#L55-L58):** (1) Resolving `O-079`—L56 still specifies *"a target over a window's options, with a weight"*, which Astra noted cannot express negative advantages or pair losses ([open-items.yaml:515](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/open-items.yaml#L515)) `[R]`; (2) **`ScorerNet` + complete-surface support in BOTH trainers**—[lookahead_distill.py:170,190](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/lookahead_distill.py#L170-L190) raises on `arch != None` and `pay_fit`, [lookahead_loss.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/lookahead_loss.py) hardcodes `AnvilNet` heads, and [rl.py:67-111](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L67-L111) lacks `atk_n`/`blk_n`, `surf_*`, and payment log-probs `[R]`; (3) **fitting `start`'s `alloc_head` and `tau`** ([scorer.py:684](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/policy/scorer.py#L684) returns zeros; `standing-rules.md:20` forbids serving un-fitted heads) and **a v2 rollout-truth value holdout** (`O-024`, `standing-rules.md:36`) `[R]`; (4) **`O-072`** (payability check), **`O-073`** (Forge's `chooseCardName` reads the opponent's library, so Rung 1 cannot imitate it!), **`O-066`** (missing store fields), **`O-086`** (option identity in `alloc_fit`/`rl`), and **`O-090`** (`dc-863109` heap OOM) `[R]`; (5) **multi-seed driver support**—[paired_arms.py:137](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/paired_arms.py#L137) refuses duplicate `(seed_base, seat)` keys, [arm_close_report.py:367](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/arm_close_report.py#L367) refuses two distinct seed checkpoints on one side, and `exact_t` ([paired_arms.py:76](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/paired_arms.py#L76)) ignores negative bounds (`-1, -2`) `[R]`.
- **Decide in the bridge/network contract now:** the `O-079` unified decision record, `ScorerNet`'s `alloc_head` placement and `value_stopgrad_trunk` switch, and option identity across all bridged choices so neither trainer forces a rebuild later `[I]`.

### 8. Evidence misstatements and unnamed threats

| Plan sentence `[R]` | Correction `[R][C][I]` |
|---|---|
| L21: *"The regularisers (the anchor to the starting checkpoint, the entropy bonus) are the same in every arm."* | `[R]` False against current code: `rl.py` has no policy-KL anchor and uses a hinge entropy floor; `lookahead_distill.py` has a dense teacher-KL anchor and no entropy term. |
| L48: *"A paired read of two networks on 10,000 pairs has a standard error of 0.37 to 0.43pp, and the four-base pooled read of 19,993 pairs has 0.27pp. So line 3 resolves a difference of about 0.6pp by sampling error."* | `[C]` Distinct trained recipes have 10k SE `0.49–0.53pp`; pooling 2 seeds on the *same* 10k games gives shared-game SE `0.38–0.40pp` (resolving `~0.8pp`), and naive 20k pooling understates SE by `1.04–1.28×`. |
| L49: *"about 2 hours for the head to head: about 32 box hours beside the calibration."* | `[C]` 10k H2H took `3.07h` (`la-h2h`) and `3.13h` (`v2-scorer-h2h`); shakedowns (`0.95h`) and precons (`0.91h`) are omitted. |
| L3 vs L51: *"The lines are frozen after the two reviews are read, and the budget after v2's calibration."* vs *"so the calibration reprices this section before the lines are frozen."* | `[R]` Direct internal contradiction on when the lines freeze. |
| L14: *"1.20 box hours an iteration against 0.44."* | `[R][C]` Accurate quote of ADR-0139 (`1.17h` vs `0.42h` no-yield gen+train; `1.28–1.30h` vs `0.47h` total `wall_used_h/iter`), but M13 control included 2-stage `-searchsurf 2` (40% of search time) and `--mc-frac 0.1`. |
| L13: *"the fit absorbs about a fifth of what the search changes."* | `[C]` `la-T05` matched `20.3%–20.6%` of top-option changes on *fired* windows (`la-R2`: `17.4%`), and only `11.7%` of 2-roll oracle `G` (`+0.00340 / +0.02918`). |
| L58: *"The pilot's generation, fit, shakedown and read drivers, which already take their round from an arm file."* | `[R]` Overstates reuse: none supports `ScorerNet`, v2 payments, multi-seed shared-game contrasts, outcome arms, or the six source-test lines. |

**Unnamed threats to validity `[R][I]`:** (1) single plain-heuristic opponent rewards heuristic exploitation (H2H and precons decide nothing); (2) pilot KL limits cap Engine's step size while Outcome has no `avg-5` stability rule; (3) unmeasured batch-size serving jitter (`O-015`) and `selfplay.py` `--wall-hours` overshoot/in-loop-read accounting (`O-035`); (4) searched arms execute ~25–40× more engine copy transitions per game than plain arms, exposing Engine unevenly to Forge crashes/OOMs (`O-027`, `O-090`).

### 9. Is this the right test at all?

**No [I].** Under the project's research rule (pay for a read only when it changes a decision or design) and the user's 12-15 direction (canonical loop as end recipe, exploration not held to it early), spending **~35–65h `iter-405`-equiv (~55–115h on v2)** upfront on a 1-round vs 1-block comparison right off Rung 1 does not earn its cost: in most plausible worlds it returns "Unresolved" and defaults to Outcome anyway, while its Block 2 does not even test a $\pi_1$-refreshed loop `[C][I]`.

**Recommended route — Outcome-first + gated mid-climb Engine probe `[I]`:**
1. **Start v2's main run on search-off Outcome PG immediately after Rung 1 (0 extra test hours, zero upfront search-training engineering delay).** It trains all v2 surfaces, measures v2's true climbing slope, builds on-policy stores, and warms `value_head` (audited against the new v2 rollout holdout).
2. **Run a 1-seed mid-climb Engine gate (~13–15h `iter-405`-equiv / ~18–24h on v2)** from a confirmed climbing rung checkpoint (e.g., after Outcome PG gains `+3–5pp` over Rung 1): 1h standalone lift gate on `start` → 1 Engine round (`~4.2h`, no plain twin in block) vs `4.2h` Outcome PG (`avg-5` endpoint, matched opponent mix) → 5k–10k paired heuristic + H2H read (`~3–6h`).
3. **Escalate only on a pass:** If Engine beats `start` (`t ≥ 1.5`) and stays competitive with Outcome (`t ≥ -0.5`), run **Stage 2 (~35–45h `iter-405`-equiv)**: 2 seeds × **2–3 truly $\pi_k$-refreshed engine rounds** vs equal-time Outcome PG, directly testing the canonical loop with 2–3× the signal. Otherwise, keep Outcome PG for the climb and test lookahead distillation as a cheap **1-round finishing step (~7h `iter-405`-equiv)** once v2 reaches its plateau.
