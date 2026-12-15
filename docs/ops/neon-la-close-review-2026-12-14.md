# Neon's review of the lookahead pilot's result and close (2026-12-14)

Brief: `data/runs/neon-2026-12-14-la-close/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Every headline figure reproduces from the workers' files | Astra recomputed the same figures apart from Neon | Holds (two independent recomputations) |
| One model error and one fallback on the damage surface in the head to head's seat-1 server log, unmentioned in the close | The session grepped `la-h2h-39697191-s1-server.log`: one `MODEL ERROR` (`assignCombatDamage: nothing to decide`) and one `FALLBACK` | Holds; the record is corrected by an appended entry |
| The closing session marked `O-010` done and wrote the charter consequence before the user signed it off | Read: the arm file's own `T05-pass` note leaves the meaning to the user | Holds; `O-010` returns to waiting-user |
| The three readings were committed at 07:47, after five of six fits had logged their evaluations | Read: the session's 07:43 status showed the user those evaluations, and the user agreed after it; the readings were first raised at 00:21 and 05:02, and no strength game had played | Holds; it changed nothing because both doses were read |
| The verify's tolerance was set after the generation stopped on the row it tolerates | Read (record, 12-14 05:02; `O-087`) | Holds, and was on the record |
| Choosing the better of two correlated doses adds about +0.14pp of bias; the doses' weight deltas have cosine 0.92 and one fit seed | Not recomputed by the session | Taken as Neon's computation; written beside the result as a caveat |
| The 05:02 record entry compares 0.6250 with a 0.6214 read on another schedule | Read: the generation's matchups are not the schedule's | Holds; corrected by the appended entry |

---

### Verdict

The pilot's figures are arithmetically sound and reproduce from the workers' `games.jsonl` files [C], and the run cleared pre-registered line 2 (`+1.13 ± 0.38pp` by game, `± 0.40pp` by matchup) without a disqualifying execution fault [C][I]. **However, the close overstates what the pass proves.** The data support a real positive gain for *these two closely coupled checkpoints against the plain heuristic on the 111-deck pool* (two-dose mean `+1.06 ± 0.37pp` by matchup, `t = +2.84`), most plausibly **+0.5 to +1.0pp** rather than firmly ≥ +1.0pp [C][I]. The `+0.13pp` margin above the line is smaller than the two-dose winner's-curse bias (`+0.14pp` at `r = 0.63`), rests on a `1.90pp` seed-base split (`+0.18` vs `+2.08pp`, `p = 0.026` by matchup), reflects one generation, one fit seed (`seed=0`), and one checkpoint per dose (`cos = 0.92` between weight deltas) where M13 saw adjacent checkpoints vary by `2.06pp`, lacks a played placebo control, and leaves head-to-head (`0.5042 ± 0.0031`, `t = +1.35`) and held-out precons (`+0.30 ± 0.76pp`, `t = +0.40`) unresolved [C][R][I]. Starting `O-011`'s source comparison with the engine is defensible only as an initial ordering with explicit caveats, and the closing session should not have marked `O-010` done or declared the charter consequence settled before user sign-off [R][I].

---

### 1. Are the figures right?

Every headline figure in [v2-lookahead-pilot.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/generated/arms/v2-lookahead-pilot.md) and [docs/data/reads/la-*.json](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/reads/la-T05-plain.json) reproduces to the printed precision directly from the workers' `workers/inv-*/games.jsonl` files (which match every merged `games.jsonl` record-for-record with zero duplicates), plus streaming `labels.jsonl` and `census.jsonl` [C].

| Read | Scope | Pairs / Games | Delta or Score | By-game SE (`t`) | Matchup SE (`t`) | Cap = 0.5 delta | Excl. worst-case bounds |
|---|---|---:|---:|---:|---:|---:|---|
| Lift (`la-lift`) [C] | 20270501 (500 mu) | 4,998 | `+1.72pp` | `±0.53` (`+3.22`) | `±0.53` (`+3.22`) | `+1.82pp` | `[+1.68, +1.76]pp` |
| T 0.05 vs 405 [C] | 20270511 (195 mu) | 4,999 | `+0.18pp` | `±0.53` (`+0.34`) | `±0.59` (`+0.30`) | `+0.07pp` | — |
| T 0.05 vs 405 [C] | 20270512 (195 mu) | 4,998 | `+2.08pp` | `±0.54` (`+3.88`) | `±0.58` (`+3.59`) | `+2.05pp` | — |
| **T 0.05 vs 405 pooled** [C] | 11+12 | **9,997** | **`+1.13pp`** | **`±0.38` (`+3.00`)** | **`±0.40` (`+2.81`)** | **`+1.06pp`** | **`[+1.10, +1.16]pp`** |
| T 0.025 vs 405 [C] | 20270511 | 4,999 | `+0.58pp` | `±0.57` (`+1.02`) | `±0.64` (`+0.91`) | `+0.56pp` | — |
| T 0.025 vs 405 [C] | 20270512 | 4,999 | `+1.38pp` | `±0.58` (`+2.37`) | `±0.60` (`+2.31`) | `+1.31pp` | — |
| **T 0.025 vs 405 pooled** [C] | 11+12 | **9,998** | **`+0.98pp`** | **`±0.41` (`+2.41`)** | **`±0.42` (`+2.35`)** | **`+0.94pp`** | **`[+0.96, +1.00]pp`** |
| T 0.05 vs T 0.025 paired [C] | 11+12 | 9,997 | `+0.14pp` | `±0.34` (`+0.41`) | `±0.34` (`+0.42`) | `+0.12pp` | `[+0.11, +0.17]pp` |
| Two-dose avg vs 405 [C] | 11+12 | 9,997 | `+1.06pp` | `±0.35` (`+3.00`) | `±0.37` (`+2.84`) | — | — |
| H2H T 0.05 vs 405 [C] | 20270513 (s0/s1) | 9,998 (4,999 idx) | `0.5042` (`s0 0.5003` / `s1 0.5080`) | `±0.0031` (`+1.35`, by idx) | `±0.0029` (`+1.43`) | `0.5042` (all 87 draws are caps) | `[0.5041, 0.5043]` |
| Precon T 0.05 vs 405 [C] | 20270516 (493 mu) | 1,999 | `+0.30pp` | `±0.76` (`+0.40`) | `±0.77` (`+0.39`) | `+0.28pp` | `[+0.25, +0.35]pp` |

Recomputed auxiliary reports also match: weighted recall `0.9080 ± 0.0098` (`7,702` head / `78` floor positives; `109,924` search rows, `0` answer rows) [C]; shakedown T 0.05 (`1` cap, `0` crashes, `2.147%` veto, `+0.055pp` pass gap) and T 0.025 (`2` caps, `0` crashes, `1.704%` veto, `+0.011pp` pass gap) [C]. (Bonus: on shakedown base 20270510's 500 games, T 0.05 read `−0.40 ± 1.77pp` and T 0.025 `−2.60 ± 1.86pp` [C].)

**Skipped, crashed, and capped games.** Every skipped game (`lagenp-s1` #506; `lard{405,T05,T025}-11-s1` #633; `lard{405,T05,T025}-12-s0` #218; `la-h2h-s{0,1}` #2218) died twice with `OutOfMemoryError: Java heap space` and was excluded from pairing (`lardT05-12-s1` #216 OOMed once, was quarantined, and replayed cleanly) [C]. Three games crashed across the pilot, all Forge engine bugs, and were voided from pairing: `lagenp-s1` #164 (`StackOverflowError` in `shouldSacrificeThreatenedCard`), `lardT05-12-s0` #1413 (`StackOverflowError` in `ComputerUtilMana`; `iter-405` won, `T025` lost), and `lardpc405-16-s0` #590 (`NullPointerException` in `getDividedValue`; `T05` lost) [C]. Capped games scored `0` in heuristic reads (`60` T 0.05 / `65` T 0.025 vs `74` `iter-405`) and `0.5` in H2H (all 87 H2H draws were caps: 55 window, 31 turn, 1 convoke loop) [C]. **None of this can change any line outcome:** even under ±1 worst-case bounds on all excluded pairs or with caps at `0.5`, T 0.05 remains `≥ +1.06pp`, Lift `≥ +1.68pp`, H2H `≥ 0.5041`, and Precon within `[+0.25, +0.35]pp` (T 0.025 touches `+1.00pp` only if both identical cross-arm OOM skips went `+1`) [C][I]. One server `MODEL ERROR`/`FALLBACK` (`assignCombatDamage: nothing to decide`) occurred in `la-h2h-39697191-s1-server.log` and is unmentioned in the close [C][R].

---

### 2. Was the pilot run as its plan says?

The core experimental design was executed cleanly: 500 unique off-schedule generation matchups (`0` overlap with the 195 schedule matchups), one jar (`a56adb3c27`, `cb9b6c55`) across all 28 run dirs, priority-only search (`0` answer rows), `--no-carry` and merged ability table throughout, `0` of `53` frozen parameter tensors moved, `alloc_fit` dropped, all 30 rule bounds unchanged from pre-generation commit `8f03e1f`, and both fit selections (`step-2000, lr=1e-5`) reproduce from all 49 `eval-*.json` files [C][R].

**Departures and post-data choices:**
1. **Build order ([v2-lookahead-pilot.md:136](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-pilot.md#L136)):** The plan required building everything "before any game is played." Generation launched at `00:22` (`8f03e1f`), while the fit grid, frozen-limits evaluator, and Part B of shakedown/reads/strict close merged at `04:09` (`ab9efc3`) during the plain arm, requiring a recall rerun at `05:00` [R].
2. **Mid-generation verify relaxation (`2d5829d`, `03:57`):** After `lagens` stopped at `03:52` on 1 `scan_mis=15` row in 109,924 (`O-087`, game 595, `applied=natural`), verify was relaxed from zero-tolerance to `≤ 0.1%` for natural-applied mismatches [R][C]. Harmless because the join already drops that row, but decided after inspecting generation output [I].
3. **Anchor hold-out fold (`5a7ec4c`, pre-gen):** The plan specifies matchup-only folds (`109` anchor dev games) [R], but [lookahead_data.py:42-49](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/lookahead_data.py#L42-L49) added a 1-in-20 by-game hold-out (`771` games, `87.7%` of the `anchor` limit's `299,210` choices), mostly from training matchups [C][R]. Sensible for variance, undocumented in the plan [I].
4. **No generation-data placebo fit:** [v2-lookahead-pilot.md:68](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-pilot.md#L68) lists the placebo as a printed diagnostic, but [lookahead_fit_grid.py](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/lookahead_fit_grid.py) ran only an eval-time `permutation_check` (identically zero in expectation) and no trained placebo fit on the generation data [R][C].
5. **Timing of the three line readings (`ae26144`, `07:47`):** Raised before the fit (`00:21`/`05:02`), agreed before any strength read, but committed 5 minutes after `fit-T0.025-lr1e-05` finished logging its evals (`07:42`; both `lr=1e-5` fits were already in [fit/run.log](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/lookahead-pilot/fit/run.log)) [R]. Moot in practice because both doses cleared selection and shakedown and H2H did not suspend [C].
6. **Minor serving discrepancy:** [h2h_read.py](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/h2h_read.py) ran with `yield_gpu=True` unlike `final_read --no-yield-gpu`, harmless with `0` yield-voids [C].
7. **Self-closed arm (`d7dcaae`, `18:50`):** The closing session filled [v2-lookahead-pilot.yaml](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/arms/v2-lookahead-pilot.yaml), resolved all four triggered rules itself (`by: the launching session`), marked `O-010` `done`, and stated the charter consequence in prose—contradicting its own `T05-pass` note (*"What the pass means for the charter's first source is the user's to say"*) [R][I].

---

### 3. How much does the result bear?

- **True gain for these checkpoints against the plain heuristic:** T 0.05 (`+1.13 ± 0.40pp` matchup, 95% CI `[+0.34, +1.92]pp`) and T 0.025 (`+0.98 ± 0.42pp`, 95% CI `[+0.16, +1.80]pp`) are **not** two independent replications [C][I]. Both came from `seed=0`, identical data order, `lr=1e-5`, and `step=2000`; their weight deltas have cosine `0.920` (rel-L2 `0.19%` vs `0.23%`), they agree on exact game outcome `88.5%` of the time (`67.8%` when T 0.05 differs from `iter-405`), and their paired diffs correlate at `r = 0.628` (`r = 0.675` across matchups) [C]. Selecting `max(T05, T025)` adds `+0.14pp` unconditional winner's-curse bias (`+0.37pp` conditional on passing at true `μ = +1.0pp`; `+0.56pp` at `μ = +0.70pp`) [C]. Under a flat prior on the two-dose mean (`+1.06 ± 0.37pp` matchup), `P(μ > 0) = 99.8%` and `P(μ ≥ 1.0pp) = 56%`; under a modest `N(0, 1.0pp²)` shrinkage prior, posterior is **`+0.93 ± 0.35pp`** (`P(μ ≥ 1.0pp) = 42%`, `P(μ > 0) = 99.6%`) [C][I].
- **T 0.05's seed-base disagreement:** `+2.08` vs `+0.18pp` (`Δ = +1.90pp`) is `z = 2.53` (`p = 0.012`) by game and `z = 2.22` (`p = 0.026`) by matchup [C]. Both sides moved: `iter-405` dipped `0.66pp` (`0.6013 → 0.5947`) while T 0.05 jumped `1.23pp` (`0.6031 → 0.6154`; T 0.025 was flat `0.6071 → 0.6085`) [C]. Leave-one-matchup-out (`[+1.04, +1.22]pp`) and leave-one-deck-out (`[+1.01, +1.29]pp`) rule out a single outlier, and cross-base matchup correlations are near zero (`−0.11` to `−0.04`), pointing to broad sampling fluctuation rather than localized deck anomalies [C][I].
- **H2H and precons:** H2H (`0.5042 ± 0.0031`, `t = +1.35`, 95% CI `[0.4981, 0.5102]`) is positive in sign and roughly commensurate with a ~`0.5–0.8pp` heuristic edge (the scorer pilot read `-0.75pp` H2H for `-0.69pp` plain), but does not exclude `0.50` and sits in seat 1 (`0.5080` vs `0.5003`) [C][R][I]. Precons (`+0.30 ± 0.76pp`, 95% CI `[-1.18, +1.78]pp`) have almost no power to distinguish `0` from `+1.1pp` [C][I].
- **One checkpoint per dose vs a recipe:** M13 saw adjacent checkpoints (`iter-063`/`064`) differ by `2.06 ± 0.64pp` [R]. Even though this fine-tune moved weights only `0.19%` (smaller than an RL step), checkpoint/fit-seed variance is completely unmeasured here; adding even `σ_ckpt = 0.5–1.0pp` widens T 0.05's recipe 95% CI to `[-0.13, +2.39]pp` or `[-0.98, +3.24]pp` [C][I].

---

### 4. What does the pass not show?

| Alternative explanation / open gap | Status on disk | Evidence |
|---|---|---|
| Optimizer/rounding drift with tilt off | **Ruled out** [R] | Step-0 identity check `gnorm_anchor_tilt_off = 0.0`; 0/261 tensors moved in 200 GPU steps [R]. |
| Anchor-store matchup leakage / deck exposure | **Weakened on disk** [C] | Non-anchor schedule matchups (64/195) gained *more* than anchor-overlap ones (131/195): T 0.05 `+1.20 ± 0.67pp` vs `+1.10 ± 0.45pp` (T 0.025 `+1.32` vs `+0.82pp`); `corr(train_exposure, gain) = −0.04` [C]. |
| Uniform pass shift or cap-reduction artifact | **Mostly ruled out** [C] | T 0.05 pass shift `−0.05pp` tilted, `−0.08pp` anchored, `+0.06pp` shakedown; cap=0.5 moves T 0.05 only `−0.07pp` (`+1.06pp`) [C]. |
| Played shuffled-Q placebo / perturbation effect | **Partially addressed offline; needs new read** [R][I] | Phase 0's offline placebo had near-zero `G` (`+0.00035`/`0`) and worse drift (`0.373` tilted KL, void trips) [R], making a placebo winrate gain unlikely [I], but no placebo was fitted on generation data or played [R]. |
| Coarse action/card heuristics vs tactical lookahead | **Partially addressed; needs new read** [C][I] | `66%` of `G` comes from the `7.7%` fired windows (`G_fired +0.0294`), `G_unfired +0.00124` is positive, and `choose_act` changed `5.25%`/`8.70%` of anchored play picks [C]; deck-level `corr(gen_lift, T05_gain) = −0.01` (noisy) [C]. Cannot separate pool-wide card heuristics from genuine state-dependent lookahead [I]. |
| Heuristic exploitation vs general MTG strength | **Needs new read** [C][R] | Trained and passed solely vs plain heuristic; H2H is `t = +1.35` (`r = +0.03` with plain gain by matchup); no Monte Carlo heuristic read [C][R]. |
| Out-of-pool generalization | **Needs new read** [C] | All 111 schedule decks appeared in the 450 training matchups; precons (`+0.30 ± 0.76pp`) are underpowered [C]. |
| Recipe repeatability, multi-iteration compounding, v2 `ScorerNet` transfer, gain per box-hour vs outcome PG | **Needs new read** [R][I] | Single seed, single checkpoint, one offline step on `AnvilNet` at `iter-405`'s plateau (`~7.8h` gen+fit) [R][C]. |

---

### 5. Does the stated consequence follow?

**Yes, narrowly, as an initial testing order for `O-011`—not as a settled choice of v2's training source [I].** Lookahead distillation cleared its pre-registered bar (`+1.13pp`, both doses positive, H2H positive in sign, shakedown clean), whereas outcome PG had no detectable trunk gradient at `iter-405`'s plateau and the critic failed gates 2–3 [C][R]. Testing the engine source first inside `O-011` therefore makes sense, **provided four caveats are written beside `O-011`** [I]: (1) the true gain on `iter-405` is likely `+0.5–1.0pp` rather than proven `≥ +1.0pp`, given winner's curse (`+0.14pp`) and the `1.90pp` base split [C][I]; (2) single-seed/checkpoint variance is unmeasured [R]; (3) strength is established only against the plain heuristic on training-pool decks (H2H and precons unresolved) [C]; and (4) `O-011` must still compare the engine against outcome PG **at equal box-hours** off the plateau and on v2's `ScorerNet` (per [standing-rules.md:60](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md#L60)) [R][I].

---

### 6. What should come next, in order?

1. **Now (0 box-h): Fix the close's misstatements (Section 7), get user sign-off on `O-010`, and record the Section 5 caveats on `O-011` [I].** Decides governance before any compute is spent.
2. **Recommended default — Do nothing more with this pilot on `iter-405` (0 box-h), and move to v2 pre-charter (`O-005`–`O-009`, `O-011`, `O-074`) [I].** Because v2 starts fresh on `ScorerNet` with complete surfaces and an upstream merge, further reads on `iter-405` cannot settle whether lookahead distillation beats outcome PG per box-hour on v2; even a true `+0.8pp` gain justifies testing the engine first in `O-011` [R][I].
3. **Only if the user wants stronger confirmation *before* funding v2 engine-source engineering — Shared-reference validation bundle on fresh base `20270514` (~4.7 box-h; 2×20 min fits + 4×1h 5,000-game arms sharing one `iter-405` reference):** run `T 0.05 seed=0 step-2000` (fresh-seed replication), a new `T 0.05 seed=1` fit (recipe repeatability), and a generation-data `T 0.05` shuffled-Q placebo fit (attribution to Q) [I]. This one bundle simultaneously resolves the `1.90pp` base split, single-seed fragility, and the missing played placebo at a third the cost of separate reads [I].
4. **Optional, only if Step 3 holds — Second distillation iteration from `T 0.05 step-2000` (~6.8 box-h: 3.5h searched gen + 1.0h plain twin + 0.3h fit + 2.0h 5,000-pair read) [I].** Decides whether gains **compound** across iterations rather than saturating after one step—the single biggest risk before building v2's loop around lookahead [I].

---

### 7. Overstatements and misstatements in the record, plan, registry, and `CLAUDE.md`

1. **[m13-running-record.md:1421](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1421):** *"One game crashed in the reads: game 1413 of `lardT05-12arm-s0-20261214-114926`…"* — **Correction:** **Two** games crashed in `la-reads` (also `lardpc405-16arm-s0` #590, `NullPointerException` in `getDividedValue`, which reduced `la-precon` to 1,999 pairs), plus `lagenparm-s1` #164 (`StackOverflowError`) in generation [C]. Also note the 1 server `MODEL ERROR`/`FALLBACK` (`assignCombatDamage`) in `la-h2h-39697191-s1-server.log`, omitted beside line 1418's *"The battery reports no anomalies"* (H2H runs no battery) [C][R].
2. **[m13-running-record.md:1381](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1381):** *"That is level with `iter-405`'s with-lookahead read of 0.6214 on the earlier pin."* — **Correction:** Do not compare raw winrates across schedules; plain `iter-405` scored `0.6080` on the 500 generation matchups vs `0.5980` on the 195 schedule matchups (`+1.0pp` easier pool), so `0.6250` reflects a `0.60pp` smaller priority-only no-carry lift (`+1.72 ± 0.53pp` vs `+2.32 ± 0.55pp` with carry and answer-search) [C][R].
3. **[v2-lookahead-pilot.md:129](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-pilot.md#L129) & [m13-running-record.md:1413](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1413):** *"They differ by 0.15pp against errors of about 0.4pp each."* / *"The two doses differ by 0.15pp and are not told apart."* — **Correction:** Directly paired on the 9,997 shared games, `T 0.05 − T 0.025 = +0.14 ± 0.34pp` (`t = +0.41`; matchup SE `0.34pp`), not `0.15pp` against independent ~0.4pp errors (the `0.01pp` difference is unpaired crash #1413) [C].
4. **[v2-lookahead-pilot.md:117](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-pilot.md#L117) & [L130](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-pilot.md#L130):** *"A pass on line 2, by a narrow margin on the line and a clear one over zero."* / *"It is three errors over zero."* — **Correction:** Qualify "clear over zero" as applying to *this single checkpoint against the plain heuristic on this deck pool* (`t = +3.00` by game, `+2.81` by matchup, `+2.67` by matchup at cap=0.5), not to the recipe (unmeasured checkpoint variance), H2H (`t = +1.35`), or precons (`t = +0.40`) [C][I].
5. **[CLAUDE.md:23](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md#L23), [m13-running-record.md:1417](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1417), & [open-items.yaml:86](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/open-items.yaml#L86):** *"By the plan's line 2 the charter's test of the three sources starts with the engine."* (with `O-010` set `state: done`, and `CLAUDE.md` omitting the `1.90pp` base split, matchup SEs, and pair/game bases for T 0.025, lift, H2H, and precons; header at [CLAUDE.md:19](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md#L19) also still reads `2026-12-11`) — **Correction:** Keep `O-010` open/waiting-user until user sign-off (consistent with [v2-lookahead-pilot.yaml:393](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/arms/v2-lookahead-pilot.yaml#L393)), state the `1.90pp` seed-base split, matchup SEs, and sample sizes in `Now`, and qualify the line-2 consequence with the caveats in Section 5 [R][I].
