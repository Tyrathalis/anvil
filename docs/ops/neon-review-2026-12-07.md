# Neon review, 2026-12-07: the diagnostics of 12-06, the ADR-0135 correction and the promotion

**Doc status:** record · an independent review by Gemini 4 Neon (through `agy`, with command access on the user's word), with the launching session's check of each finding on top. Neon's report follows unedited below the rule.

## What was checked here, and what stands

Neon's log spans 14:07 to 14:26 on 12-07. `git status` in both repositories showed only this file afterwards.

| Neon's finding | Checked here | Stands? |
|---|---|---|
| The verdict reversal is supported: `iter-173` over `iter-177` by +3.91 ± 0.48pp paired; serving +0.06 ± 0.30pp | The unpaired figures match the reports on file; the paired figures were not recomputed here | Stands. It agrees with this session's reading and tightens it. |
| The promoted average was built only after its endpoint `iter-173` had won its head to head; the ADR's "chosen on `kl_mu` alone" omits that | True by the record's own order of entries (12-06 12:05, then 18:22) | Stands. The ADR addendum understates the selection. |
| The plain pass fails when clustered by game index: t = +1.99 | Recomputed: +1.42 ± 0.71pp, t +1.99 over 2,500 indices | Stands. The gate's own unit (games) gives +2.03; the pass turns on the unit. |
| "Pre-spike" is wrong: iterations 164 to 167 had already spiked, and 169 to 172 sat at about twice the earlier median | Recomputed mean `kl_mu`: 0.043, 0.040, 0.035, 0.032 at 164 to 167; 0.028 to 0.022 at 169 to 172; median 0.012 over 140 to 154 | Stands. The average sits between two spikes. |
| `iter-177`'s promotion reads (−1.91, −2.10pp) were on the earlier jar and scoring rule, and were set beside the pin's +1.44, −0.33pp as if on one scale | `data/runs/m13-promo/ns/promo.md` pairs with the pre-pin references (0.6064, 0.5099) on `forge-b2-mcguard.jar` | Stands. This session's "on these seeds" comparison mixed jars. |
| `ns-avg5` over `ctl2-avg5`, paired on shared seeds: +1.46 ± 0.72pp | Recomputed with `paired_arms.py`: +1.46 ± 0.72pp (t +2.04) | Stands. The record gave it unpaired as +1.5 ± 1.0pp. |
| `avg_ckpts.py` carries the last input's `alloc_fit` (a threshold fitted 11-07 for the search-off average) | The promoted checkpoint's config holds `alloc_fit` with `tau` 0.01855, fitted 2026-11-07 | Stands. It matters to any searched read or arm from the checkpoint, not to the network-alone reads. |
| `m13-plan.md` line 134 still says the final iteration "lost about 2pp to its batch order" | Read: it does | Stands; corrected in the filing commit. |
| The state table prints `iter-405`'s precon figure as 0.4092 (the retired scoring rule; 0.4095 under the current one) | The 12-07 read's reference column reads 0.4095 | Stands; corrected in the filing commit. |
| No `docs/data/arms/m13-nosearch.yaml` was written for the revised close and the promotion | True | Stands. The close script built on 12-05 was not used on 12-07. |
| The average casts 19 to 22% more spells a game than `iter-405`, with more vetoes and more precon caps; its value head reads worse on holdout | Caps (20 to 46 on precons) match the read; the cast, veto and value figures were not recomputed here | Not checked here. |
| Serving caveats: the Monte Carlo reference ran on an earlier Python tree; `iter-405`'s pin reads logged an empty card table (traced as inert) | Not recomputed here | Not checked here. |
| The retrains: three of four drop, neither subsample nor order explains it, casts a game fall across `iter-060` to `064` | The reads match this session's; the cast figures were not recomputed here | The reads stand; the cast mechanism is not checked here. |

**Where the two reviews differ.** Both hold that search off does not lose to the control. They differ on the promotion. This session recommended promoting after the precon stage and withdrew its own proposal of a fresh-seed confirming read; Neon holds the promotion fragile (selection after a neighbour's win, a pass that turns on the clustering unit, an inter-spike checkpoint, no head to head of the average itself) and names the fresh-seed read as the most informative next measurement. On the points checked above Neon is right, and the withdrawal was this session's error.

---

## Neon's report (verbatim)

**Scope & limits.** Independent read-only review of the 2026-12-06/07 diagnostic reads, the 2026-12-07 ADR-0135 addendum, and the promotion of `m13-nosearch/avg-169-173`. All figures were recomputed by streaming raw `games.jsonl`, `run.json`, `metrics.jsonl`, `monitor.jsonl`, `.pt` checkpoints, and server logs via `uv run python` scripts in `/home/tyrathalis/.cache/claude-tmp/claude-1000/-home-tyrathalis-Everything-Projects-Anvil/ee460a71-720a-41dc-b734-6af97089e01f/scratchpad/neon2/` (`$S`). No GPU work, game play, network, or git writes occurred.

**Executive verdict.** (1) **Reversing "search off loses" stands** (`iter-173` vs `iter-177`: `+3.91±0.48pp` paired, `t=+8.21`; serving/jar: `+0.06±0.30pp`). (2) **Promoting `m13-nosearch/avg-169-173` is fragile and risky as a warm start** (cleared plain by 1.2 games, `t=+1.99` index-clustered, after conditional selection on `iter-173`'s H2H win; stalled on MC; inter-spike with `+19–22%` cast inflation and degraded value head). (3) **Raw arithmetic largely matches**, with five concrete discrepancies and two uncomputed shared-seed pairings.

---

## Ranked Findings

### 1. [Critical] ADR-0135's 12-07 verdict reversal is supported; promoting `m13-nosearch/avg-169-173` is weakly justified (Q3)

**Confidence: High.** *Evidence:* `uv run python $S/recompute_all_reads.py`, `$S/analyze_retrains_and_loops.py`, `$S/analyze_loops_and_timings.py`, `$S/final_checks.py`; `data/runs/h2h-ns*`, `data/runs/m13-promo/ns-avg5/`, `data/training/m13-nosearch/{monitor.jsonl,iter-*/train/metrics.jsonl}`.

**Supported in ADR-0135 (12-07).**
- *Serving/jar did not cause the 11-29 loss.* Pairing `h2h-ns177pin-ctl` (pin `24598437de`, `m13` table) against the first 5,000 indices of `h2h-ns-ctl` (11-29, `68168fb214`, `b4s` table) gives **`+0.06±0.30pp` (`t=+0.20`)**, with `90.5%/90.8%` identical outcomes.
- *The spiked checkpoint did.* Against `m13-control/iter-064` on identical pin, table, and seed base `20261211`, `iter-173` (`0.51310±0.00391`, `t=+3.35`) beats `iter-177` (`0.47395±0.00397`, `t=−6.57`) by **`+3.91±0.48pp` (`t=+8.21` paired)**.
- *Verdict restraint.* Withdrawing "search produces the gain" while withholding "search costs strength" fits the evidence.

**Strongest case against promoting `m13-nosearch/avg-169-173`.**
- **Conditional selection and multiple testing undermine the nominal `2.00 SE` bar.** Build 3 evaluated **13 trained checkpoints/retrains** (`ctl/064`, `ns/177`, `ctl2/{060..064,avg5,064c,s64-sh1,s264-sh1}`, `ns/173`, `ns/avg-169-173`)—**11 on the same 5,000 plain seeds (`20261107`) paired against one `iter-405` draw (`0.5982`)**—plus 61 in-loop reads. Worse, ADR-0135's *"chosen on `kl_mu` alone and before it was read"* omits that `avg-169-173` was built and sent to the gate **only after** its endpoint `iter-173` won `0.5131` (`+3.35σ`) H2H (`m13-running-record.md:633,660`). Gating conditionally on a correlated neighbor's H2H win inflates false positives well past `p=0.021` (1-sided; `0.042` 2-sided).
- **Razor-thin margin; fails under index clustering.** `ns-avg5` plain vs `i405pin` is `+1.4406±0.7083pp` (`t=+2.0339`, `n=4,998`). One flipped game moves `t` by `0.0282 SE`, so the margin is **1.20 games**. Index-clustering across all `2,500` mirrored pairs (matching `h2h_read.py`'s unit) gives **`+1.4200±0.7126pp`, `t=+1.9927`** (`+1.4612±0.7120pp`, `t=+2.0522` on the `2,498` complete pairs). Nominal `0.71pp` SE ignores checkpoint-to-checkpoint SD (`0.90pp` across `ctl2/060..064`; `0.87pp` across `iter-064` retrains) and single-seed variance.
- **Inter-spike, not "pre-spike", with strong cast-aggression skew.** `iter-164..167` already spiked (`kl_mu=0.0429, 0.0398, 0.0351, 0.0325`, max `0.1101`), and `iter-169..172` stayed well above the pre-155 median (`0.0124`): `0.0284, 0.0274, 0.0260, 0.0224` (`iter-173`: `0.0158`). Censuses show `avg-169-173` casts **`+18.6%` to `+21.9%` more spells/game** than `iter-405` (`34.51` vs `29.10` plain; `33.56` vs `28.10` MC; `32.87` vs `26.97` precon), raising vetoes (`1.92→2.59%` plain, `1.90→3.01%` MC, `6.97→8.73%` precon) and precon caps (`20→46`). Its **precon gain (`+2.78±0.69pp`, `t=+4.05`, `89` decks up / `51` down; `+2.86/+2.70pp` by seat) looks genuinely real**—likely correcting `iter-405`'s passivity on unfamiliar cards—but that aggression **stalled against 8-round MC (`−0.33±0.72pp`, `t=−0.46`)**, which punishes loose casts.
- **Unverified H2H and weak warm-start state.** `avg-169-173` has **no H2H or lookahead read**, and `m13-nosearch`'s 35 in-loop reads never climbed (`iter-154..169`: `0.5825, 0.5775, 0.5725, 0.5775`). `monitor.jsonl` at `iter-169..173` shows degraded holdout value Spearman (`0.409–0.438`, mean `0.427` vs `0.460` in `ctl2`) and near-threshold anchor memorization (`gap=0.125–0.140`, after hitting `0.1577` at `iter-162`; `value_head` drifted `31.83%`). Its `alloc_head` drifted `0.00%` beneath a `0.98%`-moved trunk with stale Nov-7 `tau=0.01855`, and it trained pre-X-mask (`--ent-floor 0.08`, old jar).

---

### 2. [High] Iteration 64 retrains show systematic passivity drift; `avg_ckpts.py` is safe on weights but copies stale `alloc_fit` (Q4)

**Confidence: High.** *Evidence:* `uv run python $S/analyze_retrains_and_loops.py`, `$S/audit_commits_and_ckpts.py`; `anvil/training/rl.py:835-848,2054,2083`, `scripts/avg_ckpts.py`, `data/runs/m13-{control2-abl64,diag-1205}/`.

- **What retrains show.** `--shuffle-seed` cleanly separates order from subsampling: `cos(s64-sh1, loop64)=0.847` and `cos(s264-sh1, c-seed264)=0.800` across non-value params (vs `0.60–0.65` cross-subsample). Neither subsample nor order explains the drop: **3 of 4 read retrains lose `−1.74` to `−2.28pp` from `iter-063`** (`loop64 −2.06`, `s64-sh1 −1.74`, `s264-sh1 −2.28`; only `c-seed264` held at `−0.34pp`), and `kl_mu` fails to track it (`0.0100` drops; `0.0088` holds). Censuses identify the mechanism: `ctl2` casts/game fell monotonically across `iter-060..064` (`32.10→30.10→29.27→28.17→26.89`), and **every dropping retrain fell to `26.89–27.28` casts/g** while `c-seed264` held `28.04` (`ctl2-avg5`: `29.63`, `0.5981`).
- **What retrains do *not* show.** (a) Fresh vs. replay cause stays open: `d-fresh-only` (`cos=0.63–0.70` with all four retrains) and `e-replay-only` sit unread on disk, plus `s64-sh2` and `s264-sh2`. (b) `ValueAnchor` (`rl.py:2083`) and `alloc_rng` (`rl.py:2054`) remain keyed to `--seed` (policy weights are insulated via `--value-stopgrad-trunk`), and `rl.py` never calls `torch.manual_seed` (GPU noise: `a-seed64` `0.0202` vs `loop64` `0.0204`). (c) Whether `iter-062/063` (`+0.84/+0.74pp`) were merely high draws above `ctl2`'s flat mean (`−0.01pp`).
- **`avg_ckpts.py` audit.** Safe on `model` tensors: all 263 keys are `float32`, with **no BatchNorm, running statistics, or integer buffers**. The only persistent buffers are frozen `cards.{text,feats}`, identical across same-run inputs (`max_err=0.0e+00`); both `ns-avg5` and `ctl2-avg5` match independent float64 means to `0.00e+00`. **Two hazards:** (1) `{**ckpts[-1]}` copies `ckpts[-1]["config"]["alloc_fit"]` verbatim—binding outlier `iter-064`'s `tau=0.03259` to `ctl2-avg5` (`060..064` spanned `0.0197–0.0326`) and Nov-7 `0.01855` to `ns-avg5`; `avg_ckpts.py` should drop `alloc_fit` so searched reads/arms refit `tau`. (2) It checks shapes, not values, of frozen `cards.{text,feats}` buffers; cross-pool inputs would silently corrupt embeddings.

---

### 3. [High] Like-for-like audit passes on Dec 6–7 primary reads, with three log/code caveats (Q2)

**Confidence: High.** *Evidence:* `uv run python $S/audit_like_for_like.py`, `$S/audit_commits_and_ckpts.py`; `git diff e3941d6f..3451eb5 -- anvil/{policy,bridge}/`; `anvil/bridge/{server,sched_serve}.py`, `anvil/state/tokens.py`.

- **Verified clean:** All pin plain/precon reads (`ctl2*`, `ns-avg5`, `la405pin`), `h2h-ns173-ctl`, and `h2h-ns177pin-ctl` match on `jar_sha256=6cd8a09e8d` (`forge-audit-a2.jar`), `seed_base`, `pairs_sha256`, `bridge_seats` (`s0→s0`, `s1→s1`), `abil-cf2ca6ba-m13-qwen3` (or `abil-precon-m13-qwen3`), `sample=False`, `target_mask=True`, `seat_unrouted=0`, and `game_score.py`. Both copies of `avg-169-173.pt` share `sha256=e53e878128c2f652`.
- **Caveat 1 (`pamcckarm` MC reference):** Ran on pre-merge Python `e3941d6f` (11-30 10:38), while `ctl2/mc` (`f81df98d`) and `ns-avg5/mc` (`c19b3699`) ran post-`3451eb5` (adding `cp.has_x` gating and self-attack column-0 masking). Expected impact is tiny (`m13-c2-same` moved 3/200 games), and `jar_sha256` confirms the pin jar despite the documented stale `fork_commit=68168fb214` label. All MC reads had worker OOM skips (`pamcck`: 4 skips; `ns-avg5`: 6 skips / 12 OOMs; `ctl2`: 9 skips / 20 OOMs).
- **Caveat 2 (`promo-i405pin` `card table 0 entries` — verified inert):** Plain/precon `i405pin` server logs show `warm-up: card table 0 entries` (ran from `.claude/worktrees/control2`, lacking `../forge`) vs `36,120` on `main`. Code trace confirms under `sched_binding=off`, `card_table()` only sets `sched_pay`/`sched_afford`, which multiply `assemble.sched_proj` (exact `0.0` weight/bias in `iter-405`), leaving `sched_mask` and logits identical.
- **Caveat 3 (`la405pin` vs `ctl2` in-loop LA; `paired_arms.py`):** `la405pin` vs `i405pin` (`+2.32±0.55pp`) is clean, but comparing it with `ctl2`'s in-loop lift (`−0.05±0.70pp`) crosses seed sets (5,000 games vs 13×400 fixed seeds) and `tau` (`0.01855`, `1,153` copy calls/g vs `0.0169–0.0362`, `1,070` mean copy calls/g). `scripts/paired_arms.py` checks seeds/pairs but not `bridge_seats` or `jar_sha256` (both verified clean here).

---

### 4. [Medium] Recomputation confirms headline figures, with five discrepancies and uncomputed pairings (Q1)

**Confidence: High.** *Evidence:* `uv run python $S/recompute_all_reads.py`, `$S/final_checks.py`.

|Read|Recomputed (`games.jsonl`)|Reported|Discrepancy / Note|
|---|---|---|---|
|`h2h-ns173-ctl` (10k)|`0.51310±0.00391` (`t=+3.35`, `9,998`g)|`0.5131±0.0039`|Exact; `1` skip (`s1:1672`) omitted|
|`h2h-ns177pin-ctl` (10k)|`0.47395±0.00397` (`t=−6.57`, `9,997`g)|`0.4739±0.0040`|IEEE-754 formats `0.47395` as `0.4739`; **paired vs `ns173`: `+3.91±0.48pp` (`t=+8.21`)**; `1` skip omitted|
|`h2h-ns-ctl` (20k, 11-29)|`0.47413±0.00277` (`t=−9.34`, `19,994`g)|`0.4741±0.0028`|Exact; **paired vs `ns177pin` (first 5k): `+0.06±0.30pp` (`t=+0.20`)**|
|`la405pin` vs `i405pin`|`+2.32±0.55pp` (`t=+4.23`, `4,997`p)|`+2.32±0.55pp`|Exact (`0.6214`, `30` caps, `3` void)|
|`ns-avg5` plain vs `i405pin`|`+1.44±0.71pp` (`t=+2.03`, `4,998`p)|`+1.44±0.71pp`|Index-clustered (`2,500`): **`+1.42±0.71pp` (`t=+1.99`)**; `1` skip omitted|
|`ns-avg5` MC vs `pamcck`|`−0.33±0.72pp` (`t=−0.46`, `4,983`p)|`−0.33±0.72pp`|Exact; `6` skips / `12` OOMs omitted|
|`ns-avg5` precon vs `i405pin`|`+2.78±0.69pp` (`t=+4.05`, `5,000`p)|`+2.78±0.69pp`|Exact; **`CLAUDE.md:39` prints ref as `0.4092`** (actual `0.4095`)|
|`ns-avg5` vs `ctl2-avg5`|**`+1.46±0.72pp` (`t=+2.04`, `4,998`p)**|`+1.5±1.0pp` unp.|Shared `20261107` seeds; vs `ctl2-i063`: `+0.70±0.72pp` (`t=+0.97`); vs `ctl2-i062`: `+0.62±0.72pp`|
|`ctl2-{060..063,avg5}` vs `i405pin`|`−0.46,+0.14,+0.84,+0.74,−0.02pp`|Identical|Exact (`±0.69–0.71pp`); `avg5` vs `i064`/`i063`: `+1.30±0.64`/`−0.76±0.53pp`|
|`ctl2-i064` retrains vs `i063`|`s64-sh1 −1.74±0.63`, `s264-sh1 −2.28±0.64`, `064c −0.34±0.49`, `i064 −2.06±0.64pp`|Identical|Record (`:640`) prints `a-seed64` `0.0202` as loop's `0.0204`|
|`ns` (`iter-177`, old jar)|New rule: `−2.09`, `−2.49`, `+0.31pp`|Old: `−1.91`, `−2.10`, `+1.11pp`|Record (`:663`) compares old-rule/old-jar `−1.91/−2.10` directly with pin/new-rule `+1.44/−0.33`|

---

### 5. [Medium] Documentation drift and process gaps over 12-05 to 12-07 (Q6)

**Confidence: High.** *Evidence:* `docs/design/m13-plan.md:134-136`, `CLAUDE.md:39`, `docs/data/arms/`, `docs/design/m13-running-record.md:633-672`, `ADR-0135:221-249`.

- **`m13-plan.md:134` still carries the withdrawn batch-order claim** (*"lost about 2pp to its batch order"*) despite 12-07 commit `066b02f` editing line 5; line 136 misstates ADR-0135's 11-22 rule (Build 3 arms stay on `iter-405`; only the *next* experiment moves).
- **`CLAUDE.md:39` mixes scoring rules:** lists `iter-405` on pin as `0.5982 plain, 0.4985 MC, 0.4092 precon` (`0.4092` is retired draws=0; current rule is `0.4095`).
- **Close-packet workflow skipped on 12-07:** `scripts/arm_close_report.py` was built on 12-05 to force explicit rule resolutions, yet no `docs/data/arms/m13-nosearch.yaml` was written for the revised close and post-hoc promotion.
- **Framing & skips:** Calling `avg-169-173` "pre-spike" and "chosen on `kl_mu` alone" omits the `164–167` spike, `169–172` elevated `kl_mu`, and conditional selection after `iter-173`'s H2H win; four record entries omit `skips.json` counts (`W+L+D+C<N`).

---

### 6. [Actionable] Next measurement and next training arm, with log-derived box-hour budgets (Q5)

**Confidence: High (timings); Medium-High (strategy).** *Evidence:* `uv run python $S/analyze_loops_and_timings.py`, `$S/final_checks.py`; `data/training/m13-*/monitor.jsonl`, `data/runs/m13-diag-1205/queue.log`.

**Measured timings:** 5k plain **1.0–1.1 h**; 5k precon **1.0 h**; 5k lookahead **4.9 h** (`la405pin`); 5k MC **6.2–6.8 h**; 10k H2H **3.6–3.7 h**; 20k H2H **7.0 h**; 1-iter retrain **0.11 h** (`6.7 m`); searched loop (`ctl2`) **1.20 h/iter** (`3,883s` gen + `421s` train); search-off (`ns`) **0.44 h/iter** (`1,298s` gen + `276s` train).

**Most informative next measurement (~3.7 h minimum; ~6.7 h complete):**
1. **Fresh-seed H2H: `m13-nosearch/avg-169-173` vs `big-run/iter-405`** (10,000 games, fresh seed base e.g. `20261213`, pin `24598437de`, `abil-cf2ca6ba-m13-qwen3`: **~3.7 h**, SE `~0.39pp`; 20k = **~7.0 h**, SE `~0.27pp`) + **1.0 h** fresh-seed plain read. Directly tests the promoted checkpoint off reused `20261107` seeds, separating genuine strength from selection and plain-heuristic cast-aggression exploitation.
2. **Finish `iter-064` attribution (~2.0 h):** 5k plain reads of `m13-control2-abl64/{d-fresh-only,e-replay-only}/last.pt` (1.0 h each, already on disk).
3. *(Only if keeping search)* **~4.9 h:** 5k lookahead read of `ctl2/iter-063` (or `avg-060-064` with refitted `tau`) to test why `ctl2`'s in-loop lookahead lift dropped from `+2.32pp` to `−0.05pp`.

**Recommended next training arm:**
- **Defer `m13-soft`.** Lookahead lift vanished in `ctl2`, searched generation costs 2.7× wall-time/iter, and search-off matched or beat both controls.
- **Run search-off on the corrected tree (`m13-nosearch2`) from `big-run/iter-405` (not `ns-avg5`):** pin `24598437de`, X-mask, `--ent-floor 0.05`, loss weighting, `--anchor-every 88` (matching `ctl2`'s anchor draws/hour to prevent `m12-build1` memorization), and a **pre-registered last-5 weight average** verdict (with `alloc_fit` stripped). Starting from `iter-405` keeps Build 3 comparable and avoids `ns-avg5`'s memorized value head. Cost: **~29 h** for 65 equal-update iters (+**12 h** reads=**~41 h**), or **84 h** for ~178 equal-wall iters (+**15 h** promo + 20k H2H vs `ctl2-avg5`=**~99 h**). If `m13-nosearch2` still stalls on MC, stop tuning v1 RL at `iter-405` and move to Build 4 (ADR-0125) or the v2 representation boundary.

---

## What Could Not Be Checked

Under read-only/no-GPU/no-gameplay limits, I could not: (1) evaluate `ns-avg5` on GPU for holdout Spearman, anchor gap, or `battery.py delta` (only its five constituents' `monitor.jsonl` rows exist on disk); (2) play fresh-seed/H2H games for `ns-avg5`, `d-fresh-only`, `e-replay-only`, `s64-sh2`, `s264-sh2`, or `ctl2/iter-063` with lookahead; or (3) replay `pamcckarm` on post-`3451eb5` Python to quantify the exact `e3941d6f→3451eb5` MC serving delta.

---

## Second opinion on the next-scoping proposal (Neon, 2026-12-07 evening, read-only; verbatim)

The brief gave the user's leaning (stop reading checkpoints) and the five-point proposal now in [m13-plan.md](../design/m13-plan.md), "Proposal for the next scoping". Its timing and overhead figures are Neon's and were not rechecked here.

### a. Skipping the ~9h reads

Yes—**if Point 1 withdraws the promotion cleanly**. My earlier case for fresh-seed reads ([neon-review-2026-12-07.md](neon-review-2026-12-07.md)) was to protect future warm starts and gate references from a fragile promotion. Once arms stay on `big-run/iter-405`, spending ~9h dissecting an old-jar, pre-X-mask run transfers poorly to the corrected tree.

What is lost: knowing whether old-tree search-off truly broke `iter-405`'s plateau versus trading passivity for cast aggression (strong on precons, flat on MC), and its 65/129/173-iter curve for sizing arm length. Neither is worth 9h on a retired tree—just do not later ship or warm-start from `avg-169-173` without paying the fresh-seed read first.

### b. The five points, and `m13-nosearch2` vs. Point 4

1. **Agree, tightened:** **Withdraw** `avg-169-173` outright instead of leaving it "nominal and unused." An unused checkpoint of record invites reference drift; archive its +2.78pp precon read as exploratory.
2. **Agree, with two fixes:** Update [avg_ckpts.py](../../scripts/avg_ckpts.py) to strip `alloc_fit` and value-check frozen card buffers, and tighten the `kl_mu` guard. Last-5 averaging absorbed `ctl2`'s 1-iter drop, but would not save a 4-iter spike like `ns/174–177`.
3. **Agree:** At 0.44 vs. 1.20 h/iter with no demonstrated search lift, search-off is the right base. Catch for Point 4: [ADR-0125](../../docs/decisions/ADR-0125-value-head-track.md)'s ≤10% Layer 1 overhead assumed *searched* generation (~3,880 s/iter); on search-off (~1,300 s/iter), 1-in-4 × K=4 forks cost **~25–30% of generation (~24% of iter wall)** unless thinned.
4. **Agree strategically, with a scope caveat:** Skipping `m13-soft` and searched controls is right, and [m13-plan.md](../../docs/design/m13-plan.md) schedules Layer 1; I no longer put an 84h `m13-nosearch2` ahead of it. **Can `m13-nosearch2` and Layer 1 be one arm? Yes:** Layer 1 uses real-vis rollouts (no search needed), retires the memorizing bank, and produces Layer 2's truth stream. You trade clean attribution—and Layer 1 alone only holds value calibration, while policy gains wait on Layers 2–3. If Layer 1 takes days in a worktree (fork point + forkcheck), run a 65-iter (~29h) `m13-nosearch2` baseline on the idle box; otherwise combine them.
5. **Agree:** Drop `iter-064`'s fresh-vs-replay reads; 3 of 4 retrains fell regardless ([m13-running-record.md](../../docs/design/m13-running-record.md)), and last-5 averaging absorbs single-iter drops.

### c. One cheapest pre-launch measurement

No multi-hour checkpoint read is needed. Run a **1-iteration search-off replay and sampled smoke on the corrected tree (~15 min)**: per [standing-rules.md](../../docs/standing-rules.md) (ADR-0119), dropping search/distill/alloc losses re-sizes AdamW trunk steps, and we lack corrected-tree search-off telemetry to set the post-X-mask `kl_mu` guard or verify `--first-iter-gate`. (Once Layer 1 builds, add one ~0.5h forked iteration to measure actual rollout overhead.)

### d. What the scoping session must also decide

- **ADR-0125's unpinned bars and goal:** fork rate/`K`, rolling window `W`, holdout size, K=4 RankNet re-base, tie-averaged Build 1 holdout recompute, re-priced search-off overhead bar, and whether the goal is V-trace policy gain (Layers 2–3), reopening lookahead, or Ante.
- **Length and Build 3 closeout:** 65 equal-update vs. 84h equal-wall iters; formal `m13-soft` deferral ([ADR-0135](../../docs/decisions/ADR-0135-m13-build3-arms.md)); `m13-nosearch` close YAML ([arm_close_report.py](../../scripts/arm_close_report.py)); whether `IgnorePkg` pins hold through Build 4.
- **Guards and read hygiene:** tightened post-X-mask `kl_mu` line, `--guard-veto-mult 2.5`, `--anchor-every` (if fixed-bank), index-clustered gating (matching H2H), and rotating the overused `20261107` seeds.
- **Plateau stop rule:** what flat result ends v1 RL at `iter-405` for the v2 boundary or pool growth.

### Where I am unsure

- **Corrected-tree search-off behavior:** `ctl2` drifted passive (62% cast→pass) while old `ns` turned aggressive; without `ns2`, it is unclear which corrected-tree search-off inherits.
- **Whether value unsticks `iter-405` without search:** value enters only via V-trace baselines, earlier reads found value wasn't the main 1pp cap, and the +3.3pp `v0` bias stays unattributed.
- **Layer 1's build time, exact overhead** (25–30% is extrapolated), and whether last-5 averaging stays neutral on an improving value head.

### Recommendation

Withdraw `m13-nosearch/avg-169-173`, skip the 9h of old-tree reads, and pivot scoping to search-off plus [ADR-0125](../../docs/decisions/ADR-0125-value-head-track.md) under pre-registered last-5 averaging and a tightened `kl_mu` guard. Run a 15-minute corrected-tree search-off replay/smoke first, then combine search-off with Layer 1 into one arm if the fork point lands quickly—or run a 65-iter (~29h) `m13-nosearch2` baseline on the idle box while Layer 1 is built. Frame Layer 1 as the truth-stream foundation for Layers 2–3, with its search-off overhead bar re-priced, rather than expecting it alone to break `iter-405`'s plateau.
