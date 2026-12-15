# Neon's review of the second round's close and the next steps (2026-12-15)

Brief: `data/runs/neon-2026-12-15-la-round2-close/brief.md`. The commit reviewed is `b30364c`. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Every headline figure reproduces from the workers' files | Astra recomputed the same figures apart from Neon; the chain's `lines.json` and the packet agree | Stands |
| Eight strength games crashed with `StackOverflowError` (2 of `la-R2`'s, 3 of `la-T05`'s, 3 of `iter-405`'s), and the record left them out | The six read logs print 1, 1, 1, 1, 2 and 2 crashes; `lines.json` counts 2, 3 and 3 voids | Holds. The record's 12-15 correction entry and the plan's result section name them |
| Three server logs hold one `assignCombatDamage: nothing to decide` model error and fallback each | `grep` of `data/runs/l2rd*-arm-server.log`: `l2rdR2-17`, `l2rdT05-17`, `l2rd405-18` | Holds. Named in the correction entry; routed in `O-090` with `O-009` |
| All eight skipped games of the pilot and the round involve `dc-863109` and died of heap exhaustion; the `la-R2` skips can move the read only down | Not recomputed by the session; Astra reports the same deck and cause apart from Neon | Taken from the two reviews; `O-090` |
| The close's list change weakens `--strict` for any arm outside `EVIDENCE_ARMS`: two different networks pass by being listed | Read: the check was set equality on the arm file's word | Holds. Fixed: a multi-file side's files are read from its manifests and must be on disk with those hashes, one state-dict digest and equal serving configs (`one_network_problems`). The real pooled read passes; `iter-405`'s file beside `la-T05`'s is refused |
| Two tests were rewritten for the closed file, not three; neither keeps its coverage | Read | Holds. The unfilled arm file is back as a fixture (the file at `c1c7dcf`) with its dry-run test; the closed file's test requires the five resolutions; a two-file pass and an unequal-network refusal are tested |
| "+0.4 to +0.8pp" quotes two point estimates as a range | Read | Holds. The plan, `O-011` and `Now` give each figure its interval and its selection |
| "As much as it lifted `iter-405`" is not established (−0.10 ± 0.75pp) | Arithmetic on the two lifts | Holds. Corrected |
| The four-base spread does not establish extra base-level variance | Neon's and Astra's statistics agree (9.72 by game); one base drives it | Holds. The correction entry says it raises the possibility and does not establish it |
| Step 2,000 missed the checkpoint rule's band by 0.000004 | Astra recomputed the same from the saved matchup sums | Taken from the two reviews; the rule ran as written |
| A second step under an unchanged value is the first step at half the temperature; `la-R2` gains as much G on the pilot's own fold | Astra's cross-evaluation agrees (+0.00291 against Neon's +0.00296) | Taken from the two reviews; in the plan's result section |
| M13's control was not a value-refreshed lookahead-distillation loop | ADR-0135 names the distillation and allocation shares 0.05 and 0.02; ADR-0139, decision 4, says the soft-target arm never ran and that it "distils a search that the control and search-off arms did not learn from" | Holds. The session's argument to the user is corrected in the record and to the user |
| `state-of-record.md` is still dated 2026-12-10 | Read | Not changed here: no state row moved; the date is the view's own |
| The design for `O-011`: a gated comparison from a mid-climb v2 checkpoint | A recommendation | In `O-011`'s note beside Astra's, to be written with the user |
| Run the `O-015` serving-jitter check before `O-011` pins its bases | A recommendation | Left with `O-015`; raised with the user |

---

### Verdict

The second round’s close on line 5 (`−0.27 ± 0.37pp` by game, `t = −0.73`, `95% CI [−0.99, +0.45]pp`) **stands arithmetically and procedurally**, with every headline read, recall, fit selection, and shakedown statistic reproduced from the raw worker files `[C]`. However, the close’s code change weakens `--strict` for every arm outside `EVIDENCE_ARMS` (`b30364c`) `[R][I]`, the written record omits eight strength-read `StackOverflowError` crashes and three `assignCombatDamage` server fallbacks while misstating the number of rewritten tests `[C]`, and the session’s interpretation overreaches on three points: quoting `+0.4 to +0.8pp` (two point estimates) as if it were an uncertainty range `[I]`, reading the four-base spread as proof of excess per-base variance `[C][I]`, and leaning toward a one-shot finishing step by mischaracterising M13’s control arm as a value-refreshed lookahead-distillation loop `[R][I]`. **Next, run nothing more on `iter-405` (0 box hours):** fix the close’s misstatements and `arm_close_report.py` gap, design `O-011` as a **two-stage gated comparison on mid-climb `ScorerNet`** (Stage 0: one value-refreshed engine round vs equal box hours of search-off outcome PG; Stage 1: a multi-round value-refreshed loop only if Stage 0 clears, else route lookahead distillation to a finishing step), close the desk-only pre-charter items (`O-005`–`O-009`, `O-067`, `O-068`), and proceed to the upstream merge (`O-074`) and v2 boundary `[I]`.

---

## Part A: The round and its close

### 1. Are the figures right?

Every headline figure in [v2-lookahead-round2.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/generated/arms/v2-lookahead-round2.md), [lines.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/lookahead-round2/reads/lines.json), and [docs/data/reads/la2-*.json](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/reads/la2-R2-over-T05.json) reproduces to the printed digit directly from `workers/inv-*/games.jsonl` (which match merged `games.jsonl` record-for-record with zero duplicates, zero missing seeds, and verified `game_seed`) `[C]`.

| Read [C] | Base | Pairs | Δ (pp) | Game SE (`t`) | Matchup SE (`t`) | Cap = 0.5 | No-cap (`n`) | Excl. bounds (pp) |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `la2-lift` (`T05` search − plain) | 20270502 | 4,998 | `+1.62` | `0.53` (`+3.08`) | `0.53` (`+3.05`) | `+1.70` | `+1.76` (4,936) | `[+1.58, +1.66]` |
| `la2-R2-over-T05` | 20270517 | 4,997 | `−0.36` | `0.52` (`−0.69`) | `0.54` (`−0.67`) | `−0.31` | `−0.32` (4,932) | — |
| | 20270518 | 4,998 | `−0.18` | `0.52` (`−0.35`) | `0.49` (`−0.37`) | `−0.24` | `−0.28` (4,932) | — |
| | **Pooled** | **9,995** | **`−0.27`** | **`0.37` (`−0.73`)** | **`0.38` (`−0.71`)** | **`−0.28`** | **`−0.30` (9,864)** | **`[−0.31, −0.24]`*** |
| `la2-R2-over-405` | 20270517 | 4,998 | `+0.54` | `0.61` (`+0.89`) | `0.65` (`+0.83`) | `+0.64` | `+0.65` (4,936) | — |
| | 20270518 | 4,997 | `−0.24` | `0.60` (`−0.40`) | `0.56` (`−0.43`) | `−0.19` | `−0.22` (4,936) | — |
| | **Pooled** | **9,995** | **`+0.15`** | **`0.43` (`+0.35`)** | **`0.43` (`+0.35`)** | **`+0.23`** | **`+0.21` (9,872)** | **`[+0.10, +0.20]`** |
| `la2-T05-over-405` | 20270517 | 4,998 | `+0.90` | `0.54` (`+1.67`) | `0.50` (`+1.79`) | `+0.95` | `+0.95` (4,941) | — |
| | 20270518 | 4,998 | `−0.06` | `0.53` (`−0.11`) | `0.55` (`−0.11`) | `+0.05` | `+0.14` (4,935) | — |
| | **Pooled** | **9,996** | **`+0.42`** | **`0.38` (`+1.11`)** | **`0.33` (`+1.28`)** | **`+0.50`** | **`+0.55` (9,876)** | **`[+0.38, +0.46]`** |
| `la2-T05-over-405-pooled` | 20270511 | 4,999 | `+0.18` | `0.53` (`+0.34`) | `0.59` (`+0.30`) | `+0.07` | `+0.04` (4,951) | — |
| | 20270512 | 4,998 | `+2.08` | `0.54` (`+3.88`) | `0.58` (`+3.59`) | `+2.05` | `+2.03` (4,931) | — |
| | **4-base pooled** | **19,993** | **`+0.78`** | **`0.27` (`+2.90`)** | **`0.24` (`+3.18`)** | **`+0.78`** | **`+0.79` (19,758)** | **`[+0.74, +0.81]`** |

\*Tight bounds using the observed opponent-side outcome (`[−0.32, −0.22]pp` unrestricted). Bonus: on shakedown base `20270519` (500 pairs), `la-R2 − la-T05 = −2.20 ± 1.66pp` (`t = −1.33`, 29 up / 40 down) `[C]`.

Auxiliary reports also reproduce from raw streams: weighted recall `0.9090 ± 0.0099` (`7,496` head / `75` floor positives; `96,536` head + `13,029` floor + `115,563` skip = `225,128` candidate windows; `0.487` searched; `0.0366` weighted positives/window; `0` `scan_mis`; `0` search leaks) `[C]`; shakedown `4` caps, `0` crashes, `1.676%` first-attempt veto (`238 / 14,203`), and `+0.220pp` pass gap (`86.27%` vs `86.05%` on `103,459` / `102,914` real first asks) `[C]`.

**Skipped, capped, and void games.** Wins score 1, rules draws 0.5, losses and caps 0; skipped and crashed games void both sides of a pair `[R]`. No game was yield-voided `[C]`. Eight strength games crashed with `StackOverflowError`—2 in `la-R2` (`17-s0#2290`, `18-s1#2414`), 3 in `la-T05` (`17-s0#989`, `#2290`, `18-s1#2414`), 3 in `iter-405` (`#2290`, `18-s1#1764`, `#2414`)—and three strength server logs (`l2rdR2-17`, `l2rdT05-17`, `l2rd405-18`) each logged one `MODEL ERROR`/`FALLBACK` (`assignCombatDamage: nothing to decide`) `[C]`. Neither cap rescoring nor worst-case bounds on excluded pairs moves any read by more than `0.13pp` or threatens any line `[C]`.

**Why `la-R2`’s two skipped games do not matter or indict `la-R2`.** Every single skipped game across **both** the pilot and round 2 (8 of 8: `lagenp#506`, `lard#633`, `lard#218`, `la-h2h#2218`, `l2gens#2485`, `l2genp#801`, `l2rdR2-17#1740`, `l2rdR2-18#1216`) involves one deck, [dc-863109.dck](file:///home/tyrathalis/Everything/Projects/Anvil/data/pool/decks/dc-863109.dck), and died twice from `java.lang.OutOfMemoryError: Java heap space` `[C]`. Quarantined census logs prove both `la-R2` skips died in Forge’s `Sprout Swarm` buyback+convoke token explosion: `#1740` logged `660` `Sprout Swarm` events under `Anvil(1)-dc-863109`, and `#1216` logged `611` `Sprout Swarm` events under the **heuristic** (`Heur(2)-dc-863109`) `[C]`. Across the 180 `dc-863109` games per network on bases 17–18, `la-R2` had *more* wins and *fewer* caps (`106 W / 64 L / 8 caps / 2 skips`) than `la-T05` (`105 / 66 / 9 / 0`) and `iter-405` (`103 / 67 / 10 / 0`; 2 vs 0 skips is Fisher `p = 0.50`) `[C]`. Moreover, because `la-T05` won *both* `#1740` and `#1216`, restoring them could only move `la-R2 − la-T05` *down* (`0` to `−0.02pp`, to `−0.29pp`), never up `[C]`.

---

### 2. Was the round run as its plan says?

Substantively, yes. Every decision line and the teacher hash were frozen before launch (`c1c7dcf`, `42e35fb`) `[R]`. The chain ([v2_lookahead_round2.sh](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/v2_lookahead_round2.sh)) ran unattended in `11.01` box hours (`4.34h` gen, `0.61h` fit, `0.37h` shakedown, `5.69h` reads; `rc = 0`, zero resumes) on the pinned jar `a56adb3c27` (`cb9b6c55…`), `--no-carry`, and merged abilities `[R][C]`. Generation’s 500 matchups share 0 with the pilot’s 500 or the 195-matchup schedule `[C]`. The teacher copy ([la-round2-teacher/last.pt](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/la-round2-teacher/last.pt)) matches `la-T05` on `263/263` tensors and every config key except `alloc_fit` (`tau = 0.0128`) `[C]`. The fit used `T = 0.05`, `lr = 1e-5`, `4,000` steps, `0` non-finite steps, `0/55` frozen tensors moved, all 9 evaluations inside limits, and served `step-2500` (`G = +0.00250 ± 0.00030` vs best `+0.00275 ± 0.00034` at step 3,500; band `+0.00241`, so step 2,000 at `+0.002407` missed the band by `0.000004`!) `[C]`.

**Departures and post-data choices (none alters any line):**
1. **Refitted `tau = 0.0128` (`c0090fb`):** Decided during build after inspecting pilot generation rows and discovering fitted checkpoints drop `alloc_fit`; made before any round-2 game and faithful to M13’s `0.9` recall pin `[R][I]`.
2. **Anchor hold-out split & absent generation placebo:** Inherited from the pilot (1-in-20 by-game anchor hold-out alongside matchup folds; no trained shuffled-Q placebo on round-2 data) `[R]`.
3. **`--strict` close & post-run code edit (`b30364c`):** [v2-lookahead-round2.yaml:16](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/arms/v2-lookahead-round2.yaml#L16) declared an ordinary close (not `--strict`). At close, the session ran `--strict`, hit `verified_problems` refusing the two SHAs of `la-T05` in the pooled read, and modified [arm_close_report.py](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/arm_close_report.py#L351) to accept a list `[R]`.
4. **Manual YAML fill & self-closure:** Reads and `expect` blocks were populated by hand and all five triggered rules resolved (`by: the launching session`), marking `O-089` `done` before review (unlike `O-010`, however, `O-011` was properly kept `waiting-user`) `[R]`.

---

### 3. The close’s code change

**Yes—the change in [arm_close_report.py:351](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/arm_close_report.py#L351) weakens `--strict` for every arm outside `EVIDENCE_ARMS`.** In `verified_problems`, `shas != (set(want) if isinstance(want, list) else {want})` replaces single-file enforcement (`len(shas) == 1`) with unordered set equality `[R]`. `v2-lookahead-pilot` remains protected only because it is the sole entry in `EVIDENCE_ARMS` (`arm_close_report.py:88`), where `evidence_problems` still requires `exp.get(k) == want[k]` (a single string from `pilot_applicability`) `[R]`. For `v2-lookahead-round2` and every future arm, `arm_close_report.py` never calls `first_step_weights` (the comment citing `first-step-check` is unenforceable prose) and never binds *which* run served *which* file `[R]`. Any future arm can pass `--strict` while pooling two completely different networks on one side simply by listing both SHAs in `expect` `[I]`.

**Tests rewritten in `b30364c`:** Only **two** tests in [test_lookahead_round2.py](file:///home/tyrathalis/Everything/Projects/Anvil/tests/test_lookahead_round2.py) were rewritten for the closed arm file—not three (`tests/test_arm_close_report.py` only extended `test_the_strict_close_pins_each_reads_identity`, and even there only tested a 1-element list `["a"*64]`, never a 2-file pool!) `[C]`. Neither rewritten test preserves its original coverage `[R][I]`:
- `test_the_second_rounds_arm_file_as_closed` ([L255–272](file:///home/tyrathalis/Everything/Projects/Anvil/tests/test_lookahead_round2.py#L255-L272)) replaced `test_the_second_rounds_arm_file_reads_nothing_before_its_runs`. Unlike the pilot (which froze a `v2-lookahead-pilot.prerun.yaml` fixture), round 2 dropped running `arm_close_report.py` on an unfilled file altogether and now only checks YAML structure `[R]`.
- `test_the_ordinary_close_reads_the_round_once_its_reads_are_filled_in` ([L1492–1529](file:///home/tyrathalis/Everything/Projects/Anvil/tests/test_lookahead_round2.py#L1492-L1529)) now strips `resolutions`, `verified`, and paired `expect` keys (and trims report `expect` to `tag`/`seed_bases`), so it tests ordinary pairing/rules but no longer exercises `expect` pinning or `--strict` on the round-2 arm `[R]`.

---

### 4. What does the result bear?

- **Second step (`la-R2 − la-T05 = −0.27 ± 0.37pp`, `± 0.38pp` matchup, `95% CI [−0.99, +0.45]pp`):** Rules out a second gain of pilot magnitude (`P(obs ≤ −0.27 | +1.00pp) = 0.03%`, `| +1.13pp = 0.01%`), and makes `+0.50pp` unlikely (`p = 0.018` one-sided) `[C]`. It does **not** prove zero gain or equivalence: a small gain (`+0.3` to `+0.4pp`) stays inside the 95% CI, and the design only had `19.5%` power to trigger Line 4 (`t ≥ 2`) at `+0.42pp` `[C][I]`.
- **First step (`la-T05 − iter-405`):** Clean replication on new bases reads `+0.42 ± 0.38pp` (`± 0.33pp` matchup, `t = +1.11`, `95% CI [−0.32, +1.16]pp`—not significant alone); four-base pooled reads `+0.78 ± 0.27pp` (`± 0.24pp` matchup, `t = +2.90`, `95% CI [+0.25, +1.30]pp`, still retaining ~`+0.07pp` half-weight dose-selection optimism) `[C][I]`. Pilot (`+1.13`) vs replication (`+0.42`) differ by `+0.71 ± 0.53pp` (`p = 0.18` by game, `0.17` by matchup)—consistent with regression to the mean after selecting `max(T05, T025)` `[C][I]`. **Where the session overreaches:** putting the first step at *"about +0.4 to +0.8pp"* quotes two point estimates as if they were a confidence range, understating uncertainty (the clean replication still includes zero, and the pooled CI extends to `+1.3pp`) `[I]`. A defensible summary is: a modest positive gain against the plain heuristic, likely near `+0.5–0.8pp` (clean 95% CI `[−0.3, +1.2]pp`, bias-adjusted 4-base ~`+0.7pp`), still unvalidated beyond one fit seed, one opponent, and `AnvilNet` `[I]`.
- **Lookahead lift on `la-T05` (`+1.62 ± 0.53pp`, `t = +3.08`, `95% CI [+0.59, +2.65]pp`):** Confirms two-roll lookahead still substantially lifts `la-T05` `[C]`. Comparing against the pilot’s `+1.72 ± 0.53pp` gives `−0.10 ± 0.75pp` (`95% CI [−1.57, +1.37]pp`) across different matchup sets and thresholds (`0.0128` vs `0.01855`), so saying it lifts *"as much as"* on `iter-405` overreaches—up to half the lift could be gone or unchanged `[C][I]`.
- **The four-base spread (`+0.18, +2.08, +0.90, −0.06pp`):** Cochran’s `Q = 9.72` (`df = 3`, `p = 0.021`) by game and `Q = 8.49` (`p = 0.037`) by matchup (`I² = 69%`, random-effects `τ = 0.80pp`, RE pooled `+0.77 ± 0.48pp`) `[C]`. **The session’s exploratory conclusion overreaches** (*"says a single base of 5,000 pairs is a weaker read of a checkpoint than its error suggests"*) `[I]`: (1) this test was triggered post-hoc on the selected winning dose *after* observing `20270512`’s `+2.08pp`; (2) removing `20270512` leaves `Q = 1.74` (`df = 2`, `p = 0.42`) `[C]`; (3) zero other multi-base reads show excess spread (`T025 − 405` `Q = 0.97`; `R2 − T05` `Q = 0.06`; `R2 − 405` `Q = 0.84`; `T05 − 405` on bases 17–18 `Q = 1.61`, `p = 0.20`; within-base `s0` vs `s1` on `T05 − 405` `Q = 1.59`, `df = 4`, `p = 0.81`; all 8 seat-base halves `Q = 11.32`, `df = 7`, `p = 0.13`) `[C]`; and (4) matchup ANOVA across all 4 bases shows `F = 0.82` (`p = 0.97`, negative cross-base matchup `r = −0.25` between bases 17 and 18, explaining why pooled matchup SE `0.24pp` < by-game SE `0.27pp`) `[C]`. A single 5,000-pair base (`SE ≈ 0.53pp`) is already too noisy to detect `<1pp` effects—so 10,000 pairs remain the right floor—but these data do **not** prove an extra base-level error component (though measuring `O-015` batch-size serving jitter would settle whether server runs add any shared variance) `[I]`.

---

### 5. Why did the second step not add while the lift stayed?

Direct GPU cross-evaluation of `iter-405`, `la-T05`, `la-T025`, and `la-R2` across both `devcache` folds plus weight-delta geometry **already resolves much of the mechanism on disk** `[C]`:

| Model [C] | Effective step | Pilot dev `G` vs `405` | R2 dev `G` vs `405` | Anchored `choose` KL vs `405` | Anchored `choose_act` KL vs `405` (agree) | Value MAE / bias vs `405` | Strength vs `405` (bases 11–12 / 17–18) |
|---|---|---:|---:|---:|---:|---:|---:|
| `la-T05` | 1× `T=0.05` (2k) | `+0.00340` | `+0.00289` | `0.00211` | `0.01124` (`94.85%`) | `0.0088 / +0.0045` | `+1.13` / `+0.42pp` (4-base `+0.78`) |
| `la-T025` | 1× `T=0.025` (2k) | `+0.00477` | `+0.00442` | `0.00469` | `0.02490` (`91.71%`) | — | `+0.98pp` (bases 11–12) |
| `la-R2` | 2× `T=0.05` (2k+2.5k) | **`+0.00636`** | **`+0.00539`** | **`0.00618`** | **`0.03416` (`91.09%`)** | **`0.0173 / +0.0094`** | **`+0.15pp` (bases 17–18)** |

1. **Proven on disk — frozen `V` turned Step 2 into an unanchored sharper Step 1 (`T → T/2`):** Because `value_head` stayed frozen (`corr(V_405, V_T05) = 0.9992`, `MAE = 0.0088`), Round 2’s offline target distribution had virtually identical geometry to Round 1’s (`KL 0.104` vs `0.108 nats`, `oracle max Q − Q_t = +0.0287` vs `+0.0292`, weighted positive rate `0.0366` vs `0.0380`) `[C]`. Algebraically, applying $\pi_{k+1} \propto \pi_k \exp(Q_V/T)$ twice under fixed $Q_V$ yields $\pi_2 \propto \pi_0 \exp(Q_V/(T/2))$—halving the temperature rather than running a new round of policy iteration `[I]`. On disk, `Δ1 = T05 − 405` and `Δ2 = R2 − T05` have positive cosine `+0.302` globally and **`+0.44` to `+0.58`** across priority-policy modules (`ptr_query +0.47`, `ptr_key +0.44`, `pass_head +0.50`, `cards +0.49`, `sa_emb +0.58`, `sa_proj +0.58`, `kind_emb +0.96`), while anchored heads moved orthogonally (`+0.00` to `+0.13`) `[C]`. Crucially, on **Pilot’s own** dev fold, `la-R2` beat `la-T05` by `G = +0.00296 ± 0.00041`—*more* than its own Round 2 `G` (`+0.00250`)!—and on Round 2’s dev fold, Round 1’s `la-T025` (never seeing Round 2’s games) *already* picked `la-R2`’s exact new option on **49.8% (`289/580`)** of windows where `405 == T05 != R2` `[C]`.
2. **Proven on disk — cumulative anchor drift + priority Goodharting (not collateral non-priority collapse):** Because Round 2 anchored to `la-T05` instead of `iter-405`, `la-R2`’s anchored `choose_act` KL from `iter-405` tripled to `0.0342 nats` (past `la-T025`’s `0.0249`), and frozen-head `value` bias doubled to `+0.0094` (alloc logit shift `−0.787`) `[C]`. Streaming first-differing bridged decisions on bases 17–18 pins `la-R2 − la-T05`’s entire `−27` net loss to `priority_main` (`614 up / 643 down`, net `−29`), ruling out collateral non-priority head damage (only 12 pairs, net `−2`) `[C]`. Together with the 12-05 calibration finding that 2-roll `Q` above the `0.10` acting bar—which drives `69.6%` of Round 2’s `G` (`66.3%` of Pilot’s)—had slope `−0.06 ± 0.11` against 4-roll end outcomes `[R][C]`, pushing 3× further along frozen `Q_{V_405}` pushes straight into `V_405`’s bias and extrapolation errors `[I]`.
3. **Proven on disk — most tactical lookahead remains unamortized (explaining the intact `+1.62pp` lift):** Even after two steps, `la-R2` changes only `12.9%` of tilted windows and captures only `22%` of 2-roll oracle `G` (`+0.00636 / +0.02918`); `la-T05` absorbed only `20.3%` of fired overrides `[C]`. Two-roll lookahead executes exact rules/responses on the live board state—high-dimensional tactical computation that 5,000 games across 1,701 cards cannot amortize into one forward pass `[I]`.
4. **Needs a new read:** Separating (a) Goodharting on frozen `V_405` (fixable by refreshing `V`) from (b) a 5,000-game / single-pass capacity ceiling (fixable only with more data or capacity) vs (c) irreducible runtime-search advantage `[I]`.

---

### 6. Overstatements and misstatements in the written record

| Source [R] | Quote | Correction |
|---|---|---|
| [m13-running-record.md:1465](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1465) & commit `b30364c` | *"three tests that assumed an unfilled arm file read the closed one."* | `[C]` Only **two** tests in `test_lookahead_round2.py` were rewritten for the closed arm file; the third edited test (`test_arm_close_report.py`) does not read `v2-lookahead-round2.yaml`. |
| [m13-running-record.md:1464](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1464) & [v2-lookahead-round2.md:84](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-round2.md#L84) | Mentions only skipped games and *"The battery reports no anomaly on any of the ten analyses."* | `[C]` Omits **8 strength `StackOverflowError` crashes** (`la-R2`: 2, `la-T05`: 3, `iter-405`: 3; accounting for 3 of 5 excluded pairs in `R2−T05`) and **3 server `MODEL ERROR`/`FALLBACK` events** (`assignCombatDamage`, 1 per network). Note also the packet prints 7 battery reports (10 exist on disk). |
| [v2-lookahead-round2.md:84](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-round2.md#L84) | *"Two pairs move the deciding read by 0.02pp at most."* | `[C]` Because `la-T05` won both `#1740` and `#1216`, those two skips can only move `R2 − T05` **down** (`0` to `−0.02pp`), never up; all 5 excluded pairs bound `R2 − T05` to `[−0.31, −0.24]pp`. |
| [m13-running-record.md:1462](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1462) | *"Lookahead still lifts the first step's network as much as it lifted `iter-405`... and that did not win games."* | `[C][I]` Difference is `−0.10 ± 0.75pp` (`95% CI [−1.57, +1.37]pp`) across different matchups and `tau`, so "as much as" is unestablished; *"did not win games"* slightly overstates a `95% CI` reaching `+0.45pp`. |
| [m13-running-record.md:1463](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1463) | *"chi-square about 9.7 on 3 degrees of freedom, which says a single base of 5,000 pairs is a weaker read of a checkpoint than its error suggests."* | `[C][I]` Overreaches: post-hoc on the selected winning dose, driven by one base (`20270512`; other three `Q = 1.74, p = 0.42`), with zero excess spread in any other multi-base read or within-base seats (`Q = 1.59, p = 0.81`). |
| [open-items.yaml:93](file:///home/tyrathalis/Everything/Projects/Anvil/docs/data/open-items.yaml#L93) (`O-011`) | *"the engine's gain on `iter-405` is about +0.3 to +1.9pp ... The same round puts the first step's gain on `iter-405` at about +0.4 to +0.8pp"* | `[R][C][I]` Conflates a CI (`+0.3 to +1.9pp`) with two point estimates (`+0.42` clean, `+0.78` pooled) and drops the dose-selection caveat on `+0.78pp`; clean 95% CI is `[−0.32, +1.16]pp` and pooled is `[+0.25, +1.30]pp`. |
| [CLAUDE.md:23](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md#L23) (`Now`) | States round-2 figures without matchup SEs, `R2 − 405`, or the selection-bias caveat on `+0.78pp`. | `[R]` Add matchup SEs (`±0.38`, `±0.33`, `±0.24pp`), `R2 − 405` (`+0.15 ± 0.43pp`), and the pilot dose-selection caveat on the 4-base figure. (Also [state-of-record.md:2](file:///home/tyrathalis/Everything/Projects/Anvil/docs/generated/state-of-record.md#L2) is still dated `2026-12-10`.) |
| [v2-lookahead-round2.md:66](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-lookahead-round2.md#L66) | *"the strict close passes."* | `[R]` Qualify that `v2-lookahead-round2` is not in `EVIDENCE_ARMS` (unlike the pilot) and passed `--strict` only after `b30364c` relaxed `verified_problems` to accept a SHA list without weight verification. |

---

## Part B: The next steps

### 7. Single step against loop, in theory

**Policy iteration with search (AlphaZero / ExIt)** alternates policy improvement $\pi_{k+1} = \mathcal{I}(\pi_k, V_k)$ (distilling search) with policy evaluation $V_{k+1} = \mathcal{E}(\pi_{k+1})$ (training $V$ on real outcomes of $\pi_{k+1}$) `[I]`. It compounds **only** when: (1) search strictly improves play; (2) distillation transfers part of it; (3) refreshing $V$ tracks $V^{\pi_{k+1}}$ and corrects errors where $\pi_{k+1}$ now visits; and (4) the gain per box hour exceeds cheaper model-free updates `[I]`.

**Repeating under a frozen $V$ should not be expected to compound:** algebraically $\pi_2 \propto \pi_1 e^{Q_V/T} \propto \pi_0 e^{Q_V/(T/2)}$, which merely sharpens onto the fixed noisy $Q_{V_0}$ and Goodharts on $V_0$’s errors—exactly what Section 5 proved happened to `la-R2` `[C][I]`.

**Where I disagree sharply with the session’s argument:** M13’s control arm was **not** a value-refreshed lookahead-distillation loop `[R]`. In [ADR-0135](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md), M13’s control trained ~93% on outcome V-trace PG and 5% on hard distillation of the `<1` acted window/game; **soft-target lookahead distillation (`--soft-frac`) was never run in M13** ([ADR-0139](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0139-m13-closeout.md), decision 4) `[R]`.

**Single step vs loop — rival designs or one dial?**
- **In canon / v2’s one-signal rule:** A pure ExIt loop (policy trained *only* by lookahead distillation, value trained *only* by outcomes) satisfies v2’s *"one training signal at a time"* rule and is the canonical engine-source loop `[R][I]`. A single step applied after another source is **not** a standalone training source at all—it is a post-hoc finishing pass on outcome PG, so it *is* less canonical as a training loop, though cleanly attributable as a two-phase recipe (Phase 1: outcome PG; Phase 2: +1 polish step) `[I]`.
- **In compute economics:** They are two ends of one **cadence dial $M$** (search-off value/outcome iterations per 1 search-distillation round) `[I]`. Two-roll priority search costs `3.3×` plain generation (`3.32h` vs `1.02h` for 5k games; `2.7×` per iteration in M13) `[C][R]` and currently yields only a weak operator (`+1.6pp` lift, ~`+0.5pp` transferred). Paying `3.3×` on *every* iteration ($M = 0$ or $1$) loses heavily on gain-per-box-hour unless off-plateau transfer is >`3×` larger than outcome PG’s—whereas intermittent search ($M = 10$–$25$) or a finishing step ($M = \infty$) amortizes search overhead while preserving the option to polish `[I]`.

---

### 8. Does the observed evidence pick between them?

**No, and "follow the better observed result" is not a sound rule here `[I]`.** A value-refreshed lookahead-distillation loop has **never been observed**—neither at the plateau nor during a climb `[R]`. Round 2 froze $V$ at `iter-405`’s plateau; M13 ran non-soft-target search + outcome PG at `iter-405`’s plateau (explicitly noting climb attribution is unseparated) `[R]`. Choosing a one-shot finishing step over a loop based on Round 2 + M13 compares an observed `+0.4–0.8pp` plateau polish against two mismatched null tests of *different* algorithms `[I]`. Conversely, building an 84-hour engine loop blindly is equally unsupported: on a fresh `ScorerNet`, 2-roll lookahead has a weaker early value head and only tilts priority (ignoring combat, targets, surfaces, and v2 payments that outcome PG trains simultaneously) `[R][I]`.

---

### 9. How should the engine arm of `O-011` be designed?

Use a **two-stage gated comparison off the plateau on v2’s own `ScorerNet`**, starting from a common mid-climb checkpoint $\pi_0, V_0$ (say ~45–50% vs plain heuristic, once v2’s fresh `ScorerNet` has a working value head and steep slope) at **equal box hours** ([standing-rules.md:60](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md#L60)) `[I]`:

- **Stage 0 — Mid-climb single-round gate (~12–14 box hours):**
  - **Engine arm (~4.5h):** 1 round from $\pi_0, V_0$ — 5,000 searched games (~3.5h), one `T=0.05, lr=1e-5` policy distillation fit (~0.35h), and a value-head + allocation-`tau` refresh on those 5,000 games’ outcomes (~0.25h; plus optional 2,500 plain games, ~0.5h, to check lift ceiling).
  - **Outcome-PG arm (~4.5h):** Equal wall-clock budget of search-off outcome PG (`λ ≥ 0.97`) from the exact same $\pi_0, V_0$ (~8–10 iterations, updating policy and value).
  - **Read (~3.5–4.5h):** 5,000 paired games of each vs $\pi_0$ against the plain heuristic (shared $\pi_0$ reference, `SE ≈ 0.53pp`) plus 5,000-game H2H between the two winners (`SE ≈ 0.55pp`).
  - **Decision line:** Engine advances to Stage 1 only if it beats $\pi_0$ at `t ≥ 2` **and** does not lose to outcome PG by `t ≤ −2` (or beats/matches outcome PG within 1 SE). If outcome PG beats engine clearly (`t ≥ 2`), stop the loop track, make outcome PG v2’s climbing source, and test lookahead distillation solely as a finishing step on the outcome-PG plateau `[I]`.
- **Stage 1 — Value-refreshed loop (only if Stage 0 clears; ~40–45 box hours):** 3–4 value-refreshed engine rounds (~16–18h) vs 16–18h search-off outcome PG, repeated on **2 training seeds** (`O-011`’s repeated-fit limit), read on 10,000 paired heuristic games + 10,000 H2H (`SE ≈ 0.35pp`) `[I]`.
- **Validity and blind spots of a mid-climb single round:** Stage 0 is **valid** as a fast gain-per-box-hour filter—if one 4.5h engine round cannot keep pace with 4.5h of outcome PG, paying that 3.3× tax every round is dead on arrival `[I]`. What Stage 0 **misses** (hence Stage 1 + finishing-step fallback): (1) whether refreshing $V$ actually unlocks multi-round compounding; (2) late-climb/plateau behaviour where outcome PG’s SNR collapses while lookahead still transfers; and (3) priority-only lookahead’s structural disadvantage on non-priority surfaces during early climbing `[I]`.
- **Wasted work to avoid:** Any 84-hour loop before Stage 0; multi-rate/multi-dose grids in `O-011` (pin `T=0.05, lr=1e-5`); `-searchsurf` or 4-roll search before 2-roll priority search proves competitive per box hour; and any further reads on `iter-405` `[I]`.

---

### 10. Should the single step itself be made stronger before `O-011`?

**No—spend 0 box hours tuning the single step on `iter-405` before `O-011` `[I]`.**

| Lever | Worth it before `O-011`? | Reason |
|---|---|---|
| **More rolls (e.g. 4)** | **No** `[C][I]` | Two rolls already agree in sign `91.3%` (`91.9%` in pilot); 4 rolls doubles generation cost (~6.5h) for minor reliability gain (`0.90 → 0.95`) without fixing leaf-value bias. |
| **More games (10k–20k)** | **Wait** `[I]` | Doubles/quadruples round cost (7–13h), hurting equal-box-hour viability; check data saturation offline via subsample curves on existing 5k games first (`standing-rules.md:70`). |
| **Longer fit / higher LR** | **No** `[C][I]` | `G` already flattens at 2k–3.5k steps (`+0.0034 → +0.0037` pilot, `+0.0025 → +0.0027` R2); `lr=3e-5` fails `x` limits everywhere; pushing further recreates `la-R2`’s over-sharpening/drift. |
| **Both doses (`T=0.05, 0.025`)** | **No** `[C][I]` | `T=0.025` lost `−0.14 ± 0.34pp` to `T=0.05`, tripped void limits, doubled `choose_act` drift, and adds `+0.14pp` winner’s-curse bias at 2× cost. |
| **Value refresh on gen games** | **Inside `O-011` only** `[I]` | Irrelevant to a single finishing step (served without search); essential between loop rounds, but refitting `V` on 5k off-policy games at `iter-405`’s plateau is weak and non-transferable to `ScorerNet`. Build it (~15 min GPU) directly into `O-011` Stage 0/1. |

---

### 11. What should come next, in order?

**Do not spend another box hour on `iter-405` `[I]`.** Every remaining open question belongs to v2’s `ScorerNet`, complete decision surface, and off-plateau climb.

| Order | Step | Rough box cost | What it decides |
|---|---|---:|---|
| **1 (first)** | **Close-out fixes (desk):** apply Section 6 record corrections; require a weight-identity proof (or `EVIDENCE_ARMS`) for list-SHAs in `arm_close_report.py`; restore an unfilled-arm fixture test in `test_lookahead_round2.py`. | **0 h** | Keeps strict-close guarantees intact before any v2 arm uses `--strict`. |
| **2** | **Write `O-011` with the user (desk):** pin the Section 9 two-stage gated `O-011` design (mid-climb `ScorerNet`, Stage 0 single value-refreshed round vs equal-hour outcome PG, Stage 1 loop only on pass, else finishing step). | **0 h** | Resolves `O-011`’s `waiting-user` block without wasting box time on `iter-405`. |
| **3** | **Close remaining desk pre-charter items & draft v2 charter:** `O-005` (unified cap/draw/void contract), `O-007` + `O-067` + `O-068` (bridge contract, play-or-draw/decline, modal target aiming, side-effect-free payability mask), `O-006` (event stream schema), `O-008` (learnable stops), `O-009`/`O-055` (loop prune + smoothed `tau`), and `O-059` (delete big-run labels). | **0 h** | Locks v2’s store format, bridge contract, and charter so fork work lands in one clean boundary. |
| **4 (optional)** | **Run `O-015` serving-jitter check** (repeat 500–1,000 games to measure batch-size nondeterminism). | **0.5–1 h** | Optional: settles whether server batching contributes to cross-run variance before `O-011` pins serving/base counts. |
| **5** | **Execute `O-074` upstream Forge merge + `forkcheck` proof**, implement v2 boundary, climb fresh `ScorerNet` to mid-climb reference, then run **`O-011` Stage 0** (and Stage 1 only if triggered). | **~2 h** merge proof; **12–14 h** Stage 0 (+40–45 h only if Stage 1) | Picks v2’s actual first training source on the real architecture and regime. |
