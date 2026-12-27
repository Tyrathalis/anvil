# Neon review, 2026-12-26: the design of v2's imitation fit

**Doc status:** record · an independent review by Gemini 4 Neon (`agy`, plan mode in its sandbox, with no shell, 20:47 to 20:58), with the launching session's check on top and the report unedited below the rule but for its links' roots. It had the launching session's figures (`figures.md` beside its brief in `data/runs/neon-2026-12-26-v2-fit/`), so its figures are no second measurement. Astra reviewed the same brief apart ([review](gpt-v2-fit-review-2026-12-26.md)).

**Its verdict is not to stop the live fit, and that the recipe is not yet stable enough for the larger budgets.** Both reviews found the shared clip, the order of sets, the count of examples and the waste of the thinning, each on its own.

| Finding | Checked here | What was done 12-26 |
|---|---|---|
| "Level" is nine tenths `priority` and `pay` | Holds: 86.7% of the held-out answers | Nothing: the rule is the user's (`O-233`) |
| The thinning encodes what it throws away | Holds, by reading | Nothing (`O-233`) |
| Weights still grow between 4,000 and 8,000 steps | Holds in the figures; whether they go on is what the live fit shows | The health check on each state |
| A cap on a pass's leaves is missing | True, and small: a thousand leaves take 0.017 GB, so tokens bind first (measured 12-26) | Nothing |
| `beta2` 0.95, weight decay, QK-norm | Not checked; no figure of ours bears on them | Nothing |
| The held-out value cross-entropy as the canary | 0.691, 0.630, 0.674 and later 0.603 on the states it names: it moves by the trial as much as by the fault | The attention's entropy is the alarm |

---

# Review of Anvil v2 Imitation Training Design

## Verdict

**The engineering infrastructure (lossless leaf encoding, deterministic streaming, state manifests, prior/clustered evaluation) is strong, but the training recipe is fragile.** The first fit ([v2-rung-11520](../../data/training/v2-rung-11520/run.log)) failed (5/34 tasks passing) from **two independent, compounding causes**, both directly verifiable in the saved states: **(1) Pre-LN trunk residual explosion and representation collapse**, and **(2) extreme task imbalance** (`priority` + `pay` = 86.3% of draws).

The live rerun ([v2-rung-11520-r2](../../data/training/v2-rung-11520-r2/run.log)) patches the immediate early-step collapse (`lr=1e-4`, `warmup=1000`, separate `1/sqrt(20)`-scaled trunk layers, `priority=0.15, pay=0.3`), so **it will likely pass far more tasks and does not need to be killed blindly**. However, **it is not yet a stable, repeatable recipe for the 23k/46k/precon rungs**, because five concrete defects remain live in `r2` and its evaluation:

1. **Unchecked drift and 14.5-pass overfitting risk:** `r2` runs 12×–24× longer than the `v2-stab` trials (`96,000` steps) with `weight_decay=0.0`, no LR decay, no QK-norm, `dropout=0.0`, and ~14.5 passes over 11,520 games. Spectral and residual norms are already trending upward between 4k and 8k steps in `lr1-init-on`.
2. **Broken gradient clipping & `value_stopgrad` leakage:** `constant=64` at `batch=256` inflates gradients ~4.7×, causing `grad_clip=1.0` to clip 100% of steps; worse, global clipping in [train.py](../../anvil/v2/train.py#L481) clips the detached `value_head` together with policy/trunk, so value-head spikes (`5.0–6.4`) randomly shrink policy updates.
3. **Label noise in `set` training:** [sources.py](../../anvil/v2/sources.py#L153) trains permutation-equivariant `set` tasks with ordered single-label CE on `sorted(picks)`, injecting `0.36–0.89` nats of order noise onto `attack`, `cost`, `entity_set`, `scry`, and `tuck` (and hurting `cost`, which gates all of `CAST` = `pay`, `mode`, `target`, `cost`).
4. **Distorted budget comparison & thinning waste:** [taskread.py](../../anvil/v2/taskread.py#L371-L384) (`level()`) micro-averages agreement across all decisions—meaning **74.5% of the ±0.5pp 23k-vs-46k gate is `priority` alone** (86.7% with `pay`). Meanwhile, independent Bernoulli thinning skips 55% of unique `priority` examples at 46k games, encodes 100% of discarded examples in workers before dropping them ([stream.py](../../anvil/v2/stream.py#L213)), and breaks the unique-example count in [v2_fit_read.py](../../scripts/v2_fit_read.py#L49-L50).
5. **No first-hour health gate:** Fit 1's collapse was already visible at 19.5 minutes (`iter-0001`), yet ran 7.6 hours unflagged.

---

## 1. Why the First Fit Failed (5/34 Tasks) and What Remains in `r2`

### Finding 1A: Pre-LN Trunk Residual Explosion Killed Cross-Token Aggregation
* **Claim:** The first recipe (`lr=3e-4`, `warmup=100`, 10 deep-copied identical trunk layers, unscaled residual branches, `weight_decay=0.0`, `half_trunk=True` `bfloat16`) blew up layer-0/1 FFN residuals into the thousands, effectively disabling layers 2–9 and collapsing `state`/`ask` representations. Local-option tasks still learned; cross-card tasks (`mulligan`, `zone_one`, `entity_one`, `scry`) collapsed to the prior.
* **Measured** (from [figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L186-L347), [iter-0001/steps.jsonl](../../data/training/v2-rung-11520/run/iter-0001/steps.jsonl#L1-L150), [iter-0001/grad_norms.jsonl](../../data/training/v2-rung-11520/run/iter-0001/grad_norms.jsonl#L1-L160), and [v2-rung-11520/run.log](../../data/training/v2-rung-11520/run.log#L5-L12)):
  * **Passed in `old iter-0024`:** 5/34 played (`priority`, `confirm`, `trigger`, `ability_set` learned; `play_or_draw` copied). `pay` (`0.6371` vs `1.5365` prior) and `mode` (`0.4422` vs `0.9529`) met their own surprise/lead bar but were withheld by `CAST` because `cost` failed (`1.9619` vs `2.0317`).
  * **Residual blow-up (`old iter-0024`):** Layer 0 enters at L2 norm `45.1`, `attn 51.68`, **`ff 3739.08`** (83× jump). Layer 1 enters at `3751.8` (`attn 3178.97`, `ff 1778.62`). Layers 2–9 enter at **`8034.8 → 9571.1`** while `ff` drops to **`20.37–192.28`** (layers 5–8 `ff` is 0.2%–0.4% of the residual stream).
  * **Weight explosion started in iter-0001:** By step 4,000, `old 1` already had `L0.linear1 spec=8.0, L0.linear2 spec=9.3` (vs `lr1 1`: `2.6, 1.6`; `init 1`: `3.4, 1.2`; `thin 1`: `3.6, 1.1`), growing to `L0.linear2 spec=50.5`, `L9.linear2 spec=49.0`, `rms~0.10`, `max~0.82` by `iter-0024`. Pre-clip `grad_norm` spiked to `16.19` at step 20 (`lr=6e-5`) and `9.04` at step 139.
  * **Representation collapse:** Cross-position **`state` spread = `0.0455`**, **`ask` spread = `0.0546`** (vs `lr1`: `0.210`/`0.249`; `lr1-init-on`: `0.125`/`0.222`; `thin`: `0.132`/`0.364`).
  * **Detached value-head canary (`feats[:, 0]`):** Training value loss (where random = `4 * ln 2 = 2.7726` at `value_constant=64, batch=256`) stayed pinned at `2.747 → 2.762` (iter-1), `2.768 → 2.726` (iter-2), `2.768 → 2.753` (iter-3). Held-out value CE was **`0.689`** at 8k steps (`0.693` = random) and only `0.653` at 96k steps—vs **`0.630`** (`lr1` 4k), **`0.603`** (`lr1-init-on` 8k), and **`0.598`** (`thin` 4k).
  * **Task collapse (`old iter-0024`):** `mulligan` predicted flat `p(keep) = 0.649–0.703` across 0–6 lands (teacher: `0.091, 0.111, 0.622, 0.985, 0.983, 0.733, 0.333`), `agree 0.710 == prior`, `uncommon 0.000 of 3,759`. `zone_one` (`surprise 2.1447` vs prior `2.1422`), `entity_one` (`1.3910` vs `1.3870`), and `scry` (`agree 0.658` vs `0.676`) were at or worse than prior.
* **Inferred:**
  * **Why middle layers died in `bfloat16`:** At token L2 norm `~9,500` (`d=512`), per-coordinate RMS is `9500 / sqrt(512) ≈ 420`. In `bfloat16` (7-bit mantissa), 1 ULP on `[256, 512)` is **`2.0`** (half-ULP `1.0`). Layers 5–8 FFN outputs (`||ff|| = 20–43`, per-coordinate RMS `0.9–1.9`) are largely rounded to zero on residual addition while Pre-LN normalizes every layer's input onto the same dominant direction.
  * **Why `priority`, `confirm`, `trigger`, `ability_set`, `pay`, `mode` still learned:** In those tasks, the **option token's own local leaves** (pass literal, spell/land kind, ability text, mana color, confirmation qualifier) carry strong signal directly into `key(option)` even with degraded cross-token attention. In `mulligan`, the two options (`lit=yes`, `lit=no`) carry zero card information; all signal must flow through multi-token attention into `state`/`ask` (note `state` starts as a single identical leaf `token='state'` in [encode.py](../../anvil/v2/encode.py#L535), `state spread in = 0.000` at layer 0). `zone_one`, `entity_one`, and `scry` similarly require comparing candidate cards against board/hand/ask context.

### Finding 1B: Severe Task Imbalance Independently Starved Rare & Medium Tasks
* **Claim:** Trunk collapse alone does **not** explain `mulligan`, `entity_one`, `scry`, and `cost` staying at the prior. Task imbalance (`priority` + `pay` = 86.3%) independently starves them even when the trunk is healthy.
* **Measured** (from [iter-0024/state.json](../../data/training/v2-rung-11520/run/iter-0024/state.json#L8-L246) and [figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L112-L185)):
  * **Unthinned mix (24.58M draws):** `priority` = **74.24%** (18.25M), `pay` = **12.09%** (2.97M), leaving **13.67%** for all other 32 tasks (`attack` 2.36%, `target` 2.30%, `block` 1.40%, `zone_one` 1.29%, `mulligan` 0.54%, `entity_one` 0.46%, `scry` 0.37%, `cost` 0.36%).
  * **Healthy trunk WITHOUT thinning (`lr1-init-on`, 8,000 steps):** Residual norms are healthy (`23.2 → 45.5`, `ff 3.0–5.7`), `state`/`ask` spread is `0.125`/`0.222`, and held-out value CE is `0.603`—**yet `mulligan` is still completely flat** (`p(keep) = 0.663–0.704` across 0–6 lands, `uncommon 0.000 of 131`), and `entity_one` (`0.302` vs `0.318`), `scry` (`0.719` vs `0.722`), and `cost` (`0.252` vs `0.254`) remain at or below prior!
  * **Healthy trunk WITH thinning (`thin`, ONLY 4,000 steps—half the steps of `lr1-init-on`):** `mulligan` breaks out (`p(keep) = 0.411, 0.670, 0.798, 0.838, 0.873, 0.891, 0.873` for 0–6 lands; `surprise 0.5421` vs `0.6026`), `target` jumps `0.501 → 0.666`, `attack` `0.722 → 0.759` (`any_order 0.8268 → 0.6768`), `zone_order` `0.394 → 0.608`, `entity_one` `0.302 → 0.495`, `entity_set` `0.276 → 0.461`, `cost` `0.252 → 0.378`, `zone_one` `0.233 → 0.270`, `scry` `0.719 → 0.739` (`any_order 0.6710 → 0.6179`), and value CE hits `0.598`.
* **Inferred:** At 0.36%–0.54% share (~1 example per 256-batch), rare-task gradients are drowned out in Adam's shared trunk first/second moments by `priority`/`pay` ~99.5% of steps.

### Finding 1C: What Is Still Left in the New Recipe (`v2-rung-11520-r2`)
* **Measured** (from [v2-rung-11520-r2/run.log](../../data/training/v2-rung-11520-r2/run.log#L1-L4), [figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L317-L347), [thin/iter-0001/grad_norms.jsonl](../../data/training/v2-stab/thin/iter-0001/grad_norms.jsonl#L1-L160), [thin/iter-0001/steps.jsonl](../../data/training/v2-stab/thin/iter-0001/steps.jsonl#L3980-L4000)):
  1. **Norm/gradient upward drift with `weight_decay=0.0`, held `lr=1e-4`, no QK-norm:** Between `init 1` (4k) and `init 2` (8k), `L0.linear1 spec` rose `3.4 → 4.8`, `L0.linear2 spec` `1.2 → 1.8`, `L9.linear2 spec` `0.8 → 1.3`, and max token norm rose `~37 → 45.5`. In `thin` (4k), trunk policy grad norm rose from `~0.8–1.0` (steps 1200–1400) to `1.5–2.03` (steps 3700–3950). `r2` runs **96,000 steps** (12×–24× longer).
  2. **100% step clipping + detached `value_head` coupling:** Every step in `thin` steps 3980–4000 had `grad_norm = 3.51–8.52 >> 1.0`, and `value` grad norm spiked to `5.01–6.43`, actively attenuating policy updates through global `clip_grad_norm_`.
  3. **Remaining long-tail imbalance:** In `thin`, `priority` (39.16%) and `pay` (12.76%) still take **51.9%** of draws, while `color` (0.48%), `symbol_one` (0.30%), `damage` (0.19%), `ability_one` (0.19%), `binary` (0.14%), `number` (0.11%), `replacement` (0.10%), and `divide` (0.053%) remain 80×–740× below `priority`.
  4. **14.5-pass memorization risk** on 11,520 games with 43M params, `dropout=0.0`, `weight_decay=0.0`, held LR.
  5. **Minor init oversight ([net.py](../../anvil/v2/net.py#L133-L140)):** `linear2.reset_parameters()` leaves `linear2.bias` unscaled uniform instead of zero (whereas `self_attn._reset_parameters()` zeroes `out_proj.bias`).
* **Action & Cost:** Do not abort `r2` now; monitor `iter-0001` and `iter-0002` with a 160-game canary read (~1 min each), and prepare a branched continuation for late-run decay, decoupled clipping, and set-loss fix (details below).

---

## 2. Optimizer, Loss Scaling, and LR Schedule

### Finding 2A: Loss Scaling (`constant=64` at `batch=256`) and Global Clipping (`1.0`) Break Both Clipping and `value_stopgrad`
* **Claim:** Keeping `constant=64, value_constant=64` at `batch=256` inflates gradients ~4.2×–4.7×, turning `grad_clip=1.0` into permanent direction-only scaling on 100% of steps and leaking `value_head` gradient spikes directly into policy updates.
* **Measured / Code reading:**
  * [train.py](../../anvil/v2/train.py#L364-L365): policy loss divides by `constant=64.0`, value loss divides by `value_constant=64.0`. In `thin/iter-0001/state.json`, `1,200,807 picks / 1,024,000 examples = 1.173 picks/example` (~300 picks/batch → **4.69×** inflation).
  * [train.py](../../anvil/v2/train.py#L481): `clip_grad_norm_(params, r.grad_clip)` clips **all parameters together**.
  * In [thin/iter-0001/grad_norms.jsonl](../../data/training/v2-stab/thin/iter-0001/grad_norms.jsonl#L37-L38) (step 900), policy family norms are `leaves=3.83, trunk=1.31, scorer=1.50` (combined `4.32`), while `value=6.43`. Because both are clipped together to `1.0`, the detached value head scales the policy gradient down by `1 / sqrt(4.32^2 + 6.43^2) = 0.129` instead of `1 / 4.32 = 0.231`—cutting the policy gradient nearly in half on a step where `value_stopgrad=True` is supposed to guarantee zero influence! The same occurs at step 2050 (`value=5.01`), step 3200 (`value=4.88`), and in `lr1-init-on` (`value=3.84`).
* **Action & Cost:** Set `constant = batch` (`256.0`) and `value_constant = batch` (`256.0`) (still fixed recipe constants per contract 4.4.10), **clip `[leaves, trunk, scorer]` and `[value, alloc]` in separate `clip_grad_norm_` calls**, and set `grad_clip=1.0` (equivalent to `4.0` at `constant=64`, so <5% of healthy steps clip). Cost: ~10 LOC, zero compute overhead.

### Finding 2B: Add Decoupled Weight Decay, `beta2=0.95`, and a WSD (or Cosine) Decay Schedule
* **Claim:** `weight_decay=0.0`, `beta2=0.999`, and a permanently held LR invite Pre-LN weight growth, slow curvature adaptation, and late-run overfitting on small budgets.
* **Measured / Inferred:**
  * **Measured:** `L0.linear1/linear2` spectral norms grew ~40–50% between steps 4k and 8k in `lr1-init → lr1-init-on` (`3.4 → 4.8`, `1.2 → 1.8`).
  * **Inferred:** In Pre-LN Transformers under AdamW with `weight_decay=0.0`, weight norms drift upward, progressively shrinking effective LR on stable features while leaving unconstrained directions vulnerable to late-run spikes and memorizing 14.5-pass training boards. `beta2=0.999` (~1,000-step half-life) adapts slowly across warmup and rare-task variance spikes; `beta2=0.95` is standard for Transformers.
* **Action & Cost:**
  * **Weight decay:** `0.01–0.03` on 2D+ weight matrices only (exclude biases, `LayerNorm`, `sym`, `card_id`, `stop`). One knob, zero compute cost.
  * **AdamW betas:** `(0.9, 0.95)`, `eps=1e-8`.
  * **Schedule: Warmup–Stable–Decay (WSD)** — linear warmup `1,000–2,000` steps → stable `1e-4` for ~80% of steps → linear or cosine decay to `1e-5` (or `0`) over the last 20% (`16k–20k` steps), paired with checkpoint weight averaging ([average.py](../../anvil/v2/average.py)) over the final 2–4 states. WSD fits Anvil better than pure cosine because any checkpoint on the stable plateau can be extended or branched into an anneal (as in `v2-scorer-pilot.md`), and the decay phase can be applied to `r2`'s late checkpoint immediately. Cost: ~20 LOC, zero extra training steps.

### Finding 2C: Weighing the Owner's Two Adaptive-LR Ideas Against Standard Schedules
The recipe must stay simple and repeatable; every knob has to earn its place. **Both reactive LR ideas should be rejected**, for distinct reasons—one structural, one directly falsified by the data.

1. **Tying LR to the value head / critic — REJECT as LR controller (KEEP as held-out diagnostic):**
   * *Why it is tempting (measured):* Value CE cleanly separated collapsed `old` (`0.689` at 8k, training value flat at `2.76`) from healthy runs (`0.630` at 4k, `0.598` in `thin` 4k).
   * *Why it fails on its merits (inferred from code & design):*
     * **Detached & lagged:** Under `value_stopgrad=True`, the value head is an observer with its own Adam moments; it lags trunk changes and sees nothing of policy curvature or the 34 tasks' loss surface.
     * **High noise floor & overfitting inversion:** Binary end-of-game win/loss across ~516 decisions/game has high irreducible Bayes entropy (~0.50–0.60). On 11,520 games (14.5 passes), training value loss will keep falling as the head memorizes training winners (the exact failure behind `O-229` in [v2-first-rung.md](../../docs/design/v2-first-rung.md#L56)), signaling "keep LR high" precisely when overfitting is worst. Evaluating held-out value CE avoids memorization, but still only measures `feats[:, 0]` win prediction—policy heads on `scry`/`cost`/`pay` can still be improving or oscillating while outcome CE is flat.
     * **Wrong behavior in Fit 1:** Fit 1's collapse began in steps 10–150 (`grad_norm=16.19` at step 20), long before any run's value loss moves. Once collapsed, value loss stayed flat near `2.76`: a "cut LR on plateau" rule fires *after* layer 0 weights have already blown up (too late to undo `||x|| ~ 9500`), while a "hold/raise LR while value loss is high" rule feeds the explosion.

2. **Adjusting LR each step by extreme-weight `logz` — REJECT (empirically falsified):**
   * *Measured falsification from [figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L303-L347):*
     | Run & State | Health | `L0.linear2 spec` | `L9.linear2 spec` | `logz` range (FFN/out) |
     |---|---|---|---|---|
     | `old 1` (4k) | **Collapsing** | **9.3** | **4.4** | `1.93 – 2.27` |
     | `old 24` (96k) | **Collapsed** (`ff=3739`) | **50.5** | **49.0** | `2.30 – 2.89` |
     | `lr1 1` (4k) | Healthy | 1.6 | 1.4 | `1.47 – 1.78` |
     | `init 1` (4k) | **Healthy** | **1.2** | **0.8** | **`2.03 – 2.40`** |
     | `thin 1` (4k) | **Healthy** | **1.1** | **0.8** | **`2.22 – 2.57`** |
   * Healthy `thin 1` (`L9.linear2 spec=0.8, max=0.04`) has **`logz = 2.57`**—*higher* than collapsing `old 1` (`2.09`) and *higher* than catastrophically collapsed `old 24` (`2.36`)!
   * *Mathematical reason:* `log(c|w|) = log c + log|w|`, so `logz = (max(log|w|) - mean(log|w|)) / std(log|w|)` is **completely scale-invariant**. Multiplying an entire weight matrix by 50× does not change `logz` at all! Conversely, scaling residual projections down by `1/sqrt(20)` (`init 1`, `thin 1`) creates a dense cluster of tiny weights near zero whose heavy left log-tail inflates `logz` whenever a handful of weights learn real features. In addition, per-step reactive LR jitter breaks Adam's second-moment calibration and cross-budget repeatability.

### Finding 2D: Preferred Control Philosophy & Stability Signals (and Fit 1 Counterfactual)
* **Claim:** Keep the **LR schedule open-loop** (warmup + WSD/cosine + weight decay + QK-norm) so the recipe is simple and repeatable; use **scale-sensitive stability metrics as a circuit-breaker (abort/alert)**, not a per-step LR feedback knob.
* **Best signals to monitor / gate on:**
  1. **Trunk residual growth & sub-block ratio:** `max_l RMS(x_l) / RMS(x_0)` and `RMS(ff_l) / RMS(x_l)` (measured on 1 batch every 500 steps).
  2. **Layer projection spectral norm `spec(W)`** (3 steps of power iteration every 500 steps—<1 ms; cleanly separated `old 1` `9.3` from every healthy run `0.8–1.6` in `figures.md`).
  3. **Cross-position `state`/`ask` spread** and **pre-clip policy grad norm** (decoupled from value).
* **What this would have done in Fit 1:** Rather than trying to rescue a blown-up trunk with reactive LR tweaks, `spec(L0.linear2)` crossing `>6`, `max_l RMS(x_l)/RMS(x_0) > 10`, and `state` spread `< 0.07` (with detached training value loss flat at `2.76`) would have **hard-aborted Fit 1 within steps 500–4,000 (<20 minutes)**, saving ~7.3 hours of wasted GPU compute.

---

## 3. The Draw: Thinning, Alternatives, Pass Counts, and Budget Comparisons

### Finding 3A: Exact Pass Counts & Unseen Data Under `priority=0.15, pay=0.3`
* **Measured** (from [iter-0024/state.json](../../data/training/v2-rung-11520/run/iter-0024/state.json#L2-L260) and [thin/iter-0001/state.json](../../data/training/v2-stab/thin/iter-0001/state.json#L2-L260)):
  * **Unthinned corpus size:** 24 iters = `24,576,000` draws reached `pass=4, block=6, at=2777` out of 45 blocks (`11,520 / 256`), i.e., **4.134 passes** → **~5.945M examples per pass over 11,520 games** (**516.1 examples/game**).
  * **Thinned keep rate:** `0.7424 * 0.15 + 0.1209 * 0.30 + 0.1367 * 1.0 = 0.2843` → **`3.517×` pass-rate multiplier** (verified directly in `thin/iter-0001`: 4,000 steps reached `block=27, at=8414` = `0.605` passes/iter × 24 = **14.52 passes**, matching `4.134 * 3.517 = 14.54` to 0.1%).
  * **Exact pass counts and Bernoulli-unseen fractions over 96,000 steps (24.576M draws):**

| Budget (games) | Unthinned passes (all tasks) | Thinned: 32 unthinned tasks | Thinned `pay` (0.30): expected passes / **never seen** | Thinned `priority` (0.15): expected passes / **never seen** |
|---|---:|---:|---:|---:|
| **11,520** | 4.13 | **14.54 passes** | 4.36 / **0.6%** (`0.7^14.54`) | 2.18 / **9.4%** (`0.85^14.54`, 4.00M of 4.41M unique) |
| **23,040** | 2.07 | **7.27 passes** | 2.18 / **7.5%** (`0.7^7.27`) | 1.09 / **30.7%** (`0.85^7.27`, 6.12M of 8.83M unique) |
| **46,080** | 1.03 | **3.64 passes** | 1.09 / **27.3%** (`0.7^3.64`) | 0.545 / **55.4%** (`0.85^3.64`, 7.87M of 17.66M unique) |

### Finding 3B: What Thinning Does to Thinned Tasks, Budget Comparisons, and CPU Throughput
1. **Effect on thinned tasks (`priority`, `pay`):**
   * **Measured:** At 4,000 steps (`thin` vs `lr1-init`), reducing `priority` from 74.2% to 39.2% cost only `-0.5pp` agreement (`0.910` vs `0.915`, surprise `0.2563` vs `0.2417`) and `pay` `-0.3pp` (`0.629` vs `0.632`). Over 96k steps, `priority` still receives **9.62M draws** and `pay` **3.14M draws**—plenty to converge.
   * **Unnecessary waste from independent Bernoulli flips ([stream.py](../../anvil/v2/stream.py#L213)):** Re-drawing `rng.random() < share` on every pass leaves **55.4% of `priority` and 27.3% of `pay` completely untouched at 46,080 games** while repeating ~10% of examples 2–3×. Replacing Bernoulli thinning with **deterministic modular sharding** across passes (partition a thinned task into `K = round(1/share)` disjoint shards by deterministic hash of `(salt, game, seat, s)`, visiting shard `pass % K`) guarantees **100% unique coverage** before any repeat (at 23k games: 100% unique `priority` instead of 69.3%; at 46k: 54.5% instead of 44.6%).
2. **Severe distortion of the 11,520 / 23,040 / 46,080 budget comparison at equal 96k steps:**
   * **Epoch/overfitting confound (inferred from measured pass counts):** Unthinned, the three budgets are 4.1 / 2.1 / 1.0 passes. Thinned, they are **14.5 / 7.3 / 3.6 passes** on all 32 unthinned tasks. With 43M params, `dropout=0.0`, `weight_decay=0.0`, and held LR, 14.5 passes on 11,520 games can overfit medium/rare tasks while 3.6 passes on 46,080 games is near-optimal—confounding *data volume* with *regularization*.
   * **`taskread.level()` micro-average bias (code reading + measured shares):** [taskread.py](../../anvil/v2/taskread.py#L371-L384) defines `diff = d.sum() / n.sum()` over all held-out decisions. In the 4,608-game held-out store ([figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L5-L39)), `priority` is `1,749,539 / 2,346,991` = **74.54%** and `pay` is **12.16%** (**86.7% combined**). Between 23k and 46k games at equal 96k steps, `priority` gets the exact same 9.62M draws (6.1M vs 7.9M unique—deep in saturation). Thus 23k and 46k can easily agree within `±0.5pp` on micro-averaged agreement (`level() == True` unless a binary bar flips in `only`) **even while 46k beats 23k by +3–5pp across `attack`, `target`, `block`, `cost`, `mulligan`, `scry`, and `zone_one`**—risking an under-sized 23,040-game precon corpus!
   * **Broken `trained` count ([v2_fit_read.py](../../scripts/v2_fit_read.py#L49-L50)):** `trained = decisions // (pass + 1)` divides thinned draws by total passes (e.g., at `pass=14` in `r2`, `9.62M // 15 = 641k` instead of `4.00M` unique for `priority`; at `pass=3, block=28` on 46k games, integer division by 4 undercounts every unthinned task by ~10%, potentially pushing borderline rare tasks below `MIN_TRAINED=1000`).
3. **3.5× CPU/IPC waste ([stream.py](../../anvil/v2/stream.py#L64-L74,L203-L214)):** Workers decode and run `encoder.encode(d.pos)` on **100%** of `priority` and `pay` decisions and pickle them over multiprocessing IPC, only for `_read_blocks` in the main process to discard 85% of `priority` and 70% of `pay`! Filtering deterministically *inside the worker before `encoder.encode`* (seeded by `(salt, pass, game_key, seat, s)`) cuts encoding CPU and IPC traffic by **~3.5×**.

### Finding 3C: A Better Draw Rule With No Per-Task Hand-Set Numbers
* **Claim:** Replace hand-set `shares="priority=0.15,pay=0.3"` with a **single-knob frequency-based power-law rule**, using deterministic pass sharding.
* **Recommended rule (one hyperparameter `α` or cap `c`, zero task names):**
  * **Cleanest drop-in (pure downsampling, no rare-task duplication):** Estimate task frequencies `f_t` once from the store (or a fixed initial scan/manifest). Keep task `t` with probability:
    $$\text{keep}_t = \min\!\Big(1,\; \big(\tfrac{f_{\text{ref}}}{f_t}\big)^{1-\alpha}\Big) \quad \text{with } \alpha = 0.5,\; f_{\text{ref}} = 0.02$$
    On `cf2ca6ba`, this single rule **automatically** sets `priority` (`0.742`) → `0.164`, `pay` (`0.121`) → `0.407`, `attack`/`target` (`0.023`) → `0.93`, and every task below 2% → `1.0`—reproducing the hand-tuned shares almost exactly while automatically adapting to the precon pool (where task mix differs) and **never oversampling tiny tasks** like `free_cast` (90 unique) or `vote` (134 unique).
  * **To also lift the 15 rare tasks (`color`, `symbol_one`, `damage`, `number`, `replacement`, `binary`):** Use standard **temperature/power-law resampling** $p_t \propto f_t^{\alpha}$ ($\alpha = 0.5$) **capped at `max_upsample = 4×`** (and only for tasks with corpus count $\ge 1{,}000$), implemented within each block alongside deterministic sharding of downsampled tasks.
  * *Why not pure loss reweighting without resampling?* Pure loss reweighting preserves the original pass counts (4.1 / 2.1 / 1.0), avoiding the 14.5-pass problem, **but** at `batch=256`, tasks at 0.36% share (`scry`, `cost`) appear zero times in ~40% of batches; multiplying their loss by 10×–20× causes high batch-to-batch gradient variance and spikes. Deterministic-sharded power-law sampling keeps batches balanced and low-variance.
* **Cost:** ~60 LOC in [stream.py](../../anvil/v2/stream.py) + manifest/store task counts; zero extra GPU compute (and ~3.5× *less* CPU load once moved before `encode`).

---

## 4. The Network (`encode.py`, `V2Net`, and Multi-Card Tasks)

### Finding 4A: `set` Tasks Are Trained Against Arbitrary View-Index Order (Biggest Immediate Multi-Card Bottleneck)
* **Claim:** While technically at the loss/decoder boundary, the single largest unnecessary obstacle on multi-card tasks (`attack`, `cost`, `entity_set`, `scry`, `tuck`, `mode`, `target`, `block`) is training unordered `set` answers with ordered single-label CE on `sorted(picks)` ([sources.py](../../anvil/v2/sources.py#L153,L195)), compounded by feeding pick `place` into `pick_mem` on `set` tasks ([net.py](../../anvil/v2/net.py#L274,L307)).
* **Measured / Code reading:**
  * [encode.py](../../anvil/v2/encode.py#L636-L652) gives options no index leaf, so the network is permutation-equivariant over options and **cannot know** the view's sort order.
  * In [figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L150-L166) (`thin` 4k), ordered `surprise` vs `surprise_any` differs by **0.51 nats on `attack`** (`1.1892` vs `0.6768`), **0.89 nats on `cost`** (`2.7049` vs `1.8104`), **0.36 nats on `entity_set`** (`1.9308` vs `1.5723`), and **0.09 nats on `scry`** (`0.7104` vs `0.6179`). Every step on a `k`-pick set forces contradictory gradients (`ln(k!)` irreducible noise) whenever the network prefers picking the teacher's set in a different order.
  * Additionally, `memory(picked, place)` embeds `place` (`0, 1, 2...`) through `pick_mem` even for `set` tasks, forcing the scorer to learn `k!` distinct memory states for the same already-picked subset.
* **Action & Cost:** Replace single-label CE on `set` steps in [sources.py](../../anvil/v2/sources.py#L186-L199) with the **exact marginal any-order set loss** $-\log \sum_{j \in R} p_j$ (where $R$ is the set of remaining teacher picks at step $t$). In `sources.py`'s existing `direction` framework, its exact negative gradient is simply `direction = target - p` where `target_j = p_j / sum_{k in R} p_k` for `j in R` and `0` elsewhere (matching [taskread.py](../../anvil/v2/taskread.py#L194) exactly!). Cost: **~10 LOC, 0% FLOP overhead**, and compatible with existing checkpoints.

### Finding 4B: Leaf-to-Token Scale Mismatch and Nonlinear Pointer Binding
* **Claim:** In [net.py](../../anvil/v2/net.py#L113-L124,L204-L228), discrete `SYM` leaves start drowned by bound leaves, and every entity pointer (`self`, `opt.id.e`, `card.att`, `card.blk[]`, `stack.nodes[].tgt[]`) is passed through a **nonlinear** 2-layer MLP (`bind`) before being summed into the token bag—forcing early trunk layers to spend capacity just recovering which option/blocker/target refers to which card.
* **Code reading (inferred effect):**
  * `SYM` leaves (zone, tapped, summoning-sick, controller, token kind, task) bypass `bind` and enter at `sym.weight ~ N(0, 0.02^2)` (`path = sym.sum(1)`, coordinate std `0.028`).
  * `PTR` (`ptr_code ~ N(0,1)` → `ptr_proj` → `bind`), `NUM`, `CARD`, and `ABIL` leaves pass through Kaiming-initialized 2-layer GELU MLPs with nonzero biases, producing coordinate stds roughly **5–10× larger** than `SYM` leaves; similarly, `card_id` (`std=0.02`, 48-d) is concatenated raw with 2560-d frozen Qwen3 `card_text` with no per-branch normalization.
  * Card token `i` carries `bind("self", ptr_proj(ptr_code[i]))` ([encode.py](../../anvil/v2/encode.py#L550)); an option referencing card `i` carries `bind("opt.id.e", ptr_proj(ptr_code[i]))` ([encode.py](../../anvil/v2/encode.py#L317,L641)). Because `bind` is nonlinear and receives a different `path` vector for every role, the shared random pointer vector `ptr_code[i]` is nonlinearly scrambled before summation into 10–25 other leaves and `tok_norm`.

### Finding 4C: Trunk Attention Instability, Softmax Counting Pressure, and Static Multi-Pick Keys
* **Code reading (measured drift + inferred multi-card difficulty):**
  1. **No QK-Norm in the 10-layer Pre-LN trunk ([net.py](../../anvil/v2/net.py#L130-L141)):** PyTorch's `nn.TransformerEncoderLayer` lacks QK-Norm, leaving attention logits unconstrained under `bf16` and `weight_decay=0.0` (consistent with the upward `spec` and residual drift measured between 4k and 8k steps in `init 1 → init 2`).
  2. **Softmax averaging + frozen-text decoding pressure on counting tasks:** Face-up unmodified cards emit no `is_land`, `type`, `color`, or mana-cost leaves ([encode.py](../../anvil/v2/encode.py#L199-L203), [v2-network.md](../../docs/design/v2-network.md#L105)), so hand/board evaluation (`mulligan`, `scry`, `zone_one`, `cost`) must first extract "land? colors? CMC?" out of 2560-d Qwen3 embeddings and then count them through softmax attention (whose weights sum to 1, favoring averages over exact counts) into just two global readout tokens (`state`, `ask`). Notice in `thin` (4k), `mulligan` learned the monotonic low-land slope (`0.41 → 0.87` for 0–4 lands) but not yet the non-monotonic high-land drop (`0.89, 0.87` at 5–6 lands vs teacher `0.73, 0.33`).
  3. **Static candidate keys & single-vector bilinear bottleneck in multi-pick decoding ([net.py](../../anvil/v2/net.py#L296-L315)):** The trunk runs once. After pick 1 of an `attack`, `cost`, `entity_set`, or `scry` set, remaining candidate keys `key(vectors)` never re-attend to what was picked; all combinatorial interactions between picked card A and candidate card B must pass through one summed vector `mem` → `query([state, ask, mem])` → dot product with static `key(B)`.

### Finding 4D: Cheapest Change to Test First
* **Cheapest change overall (0% FLOPs, ~10 LOC, testable immediately on a branch of `r2`):** **Any-order marginal set loss** in [sources.py](../../anvil/v2/sources.py#L186-L199).
* **Cheapest *network* change to test first (~40 LOC in [net.py](../../anvil/v2/net.py), ~1–2% FLOPs, requires a new run—validate in a 4k–8k trial first):**
  1. Add **QK-Norm** (RMSNorm on Q and K per head) inside trunk attention and zero `linear2.bias`.
  2. **Normalize leaf-type scales** (`LayerNorm` on each payload projection and scale `sym` to match, plus `LayerNorm` on `card_text` before concatenating `card_id`) and **add `ptr_proj(ptr_code)` linearly** to the token (keeping role info via `bind` or a learned role gate, so `self`↔`opt.id.e`↔`card.att`↔`card.blk` share an unscrambled linear pointer subspace at step 0).
  3. Zero out `place` in `memory()` for `form == "set"` tasks.
* Defer heavier changes (a 1-layer post-trunk cross-attention decoder over `(mem, candidates)` or explicit `land/type/cmc` encoder leaves) until `r2` + the set-loss/pointer fixes show where genuine ceilings remain.

---

## 5. Judgement and First-Hour Failure Detection

### Finding 5A: Would the Held-Out Read Have Caught Fit 1 Early? **Yes—within 20–40 Minutes**
* **Measured** (from [figures.md](../../data/runs/neon-2026-12-26-v2-fit/figures.md#L42-L185), [v2-rung-11520/run.log](../../data/training/v2-rung-11520/run.log#L5-L10), and [v2-rung-reads/run.log](../../data/runs/v2-rung-reads/run.log#L44-L85)):
  * A full 4,608-game read took `29.5` minutes (`17:52:42 → 18:22:17`), so a **160-game canary read takes ~1 minute**.
  * At **8,000 steps (`iter-0002`, ~40 minutes into Fit 1)** on 160 held-out games:
    * **Detached value CE was `0.689`** (vs `0.693` random)—immediately proving `feats[:, 0]` was dead—whereas `lr1` reached **`0.630`** at 4k steps, `lr1-init-on` **`0.603`** at 8k, and `thin` **`0.598`** at 4k!
    * Policy tasks already showed a stark gap vs healthy `lr1-init-on` (8k): `attack` `0.606` vs `0.722` (`-11.6pp`), `target` `0.412` vs `0.501` (`-8.9pp`), `mode` `0.638` vs `0.782` (`-14.4pp`), `trigger_order` `0.595` vs `0.694` (`-9.9pp`), `pay` `0.638` vs `0.711` (`-7.3pp`), `zone_one` `0.183` vs `0.233` (`-5.0pp`).
  * Even before any held-out read, **[v2-rung-11520/run.log](../../data/training/v2-rung-11520/run.log#L5)** printed `value 2.747 -> 2.762` after `iter-0001` (**19.5 minutes**). It went unnoticed because stdout only showed micro-averaged `nll_per_pick` (`1.296 → 0.495`, 74% `priority`), the value loss was unnormalized (`2.76` instead of `0.69` nats/pos), and the held-out read was deferred until `iter-0024` (7.6 hours).
  * *Important nuance:* On a single unthinned run without a healthy baseline, `mulligan` alone at 4k–8k steps would not distinguish trunk collapse from task starvation (it was flat in both `old` and `lr1-init-on` at 8k). Combining **detached value CE** (trunk health) with **per-task surprise & `mulligan` calibration** (task balance) cleanly separates the two.

### Finding 5B: A Two-Tier First-Hour Check to Catch the Next Fault
* **Tier 1 — Online telemetry & hard circuit-breaker in `Trainer` (checked at steps 500, 1,000, and every 1,000 steps; <0.1% overhead):**
  1. **Per-layer residual & sub-block norms** on 1 batch: abort/alert if `max_l RMS(x_l) > 10 * RMS(x_0)`, or any layer has `RMS(ff_l)/RMS(x_l) > 5.0` or `< 0.01`.
  2. **Representation spread:** `std` across batch of `feats[:, 0]` (`state`) and `ask` after `out_norm`; alert if `state` spread `< 0.07` after step 1,000 (`old`: `0.0455`; healthy: `0.125–0.210`).
  3. **Max trunk spectral norm `spec(W)`** (3-iter power method), **separate `policy` vs `value` pre-clip grad norms**, and **% steps clipped**.
  4. **Bucketed training NLL** (`priority`, `pay`, `multi-card` tasks, and per-position `value` CE in nats against `0.693`) printed every iteration in [v2_train.py](../../scripts/v2_train.py#L140-L143).
* **Tier 2 — Automated 160-game held-out canary read after `iter-0001` (~20 min) and `iter-0002` (~40 min) (~2 min total compute):**
  Pass criteria by `iter-0002` (8k steps, ~40 min):
  1. **Detached `value` CE `< 0.65`** (confirms `state` carries board signal).
  2. **Macro-average `surprise_any / prior_surprise_any` `< 0.85`** across the ~15 tasks with `>= 100` held-out examples in 160 games, with `>= 12/15` strictly below prior surprise.
  3. **`mulligan` land-count separation:** `p(keep | 3–4 lands) - p(keep | 0–1 lands) > 0.15` (measured `old`: `0.00`, `lr1-init-on`: `0.01`, `thin 4k`: `+0.25`).
* **Cost:** ~60 LOC, ~3% wall-time in the first hour, 0% thereafter (or run 160-game canary every 4 iterations to detect late-run overfitting/drift!).

---

## 6. What Have We Not Asked?

1. **`taskread.level()` micro-averages over examples (74.5% `priority`, 86.7% `priority + pay`) ([taskread.py](../../anvil/v2/taskread.py#L371-L384)):** As shown in Finding 3B, this makes the 23k-vs-46k precon budget decision nearly blind to large gains on combat/targeting/mulligan/cost/scry. **Fix:** Add a **macro-averaged** agreement & surprise-ratio interval over all tasks with `>= 100` held-out examples (or all non-`priority` tasks) as a second gate inside `level()`.
2. **Unimplemented bar condition 3 & corrupted `trained` count in [v2_fit_read.py](../../scripts/v2_fit_read.py#L12,L49-L50):** Line 12 notes `"The bar's third condition, a gradient into each new input, is not read here."` Meanwhile `trained = decisions // (pass + 1)` misreports unique counts under partial passes and thinning. Both should be fixed before certifying any rung.
3. **Train vs. serve precision parity (`half_trunk=True` `bf16` vs `fp32`) and unguarded leaf-count OOMs:**
   * Imitation trains the trunk in `bfloat16`, while `taskread.read`, outcome training, and serving run in `float32` ([train.py](../../anvil/v2/train.py#L92)). Nobody measures the `bf16` vs `fp32` logit/agreement delta on a fitted state (which grows if residual norms drift).
   * [v2-rung-reads/run.log](../../data/runs/v2-rung-reads/run.log#L20-L42) OOM'd inside `V2Net.tokens -> bind -> gelu` (`Tried to allocate 3.22 GiB`). Although `PART_TOKENS=16384` was later added to `taskread.read`, `cut()` ([train.py](../../anvil/v2/train.py#L71-L79)) bounds padded tokens `B * T` and **not total leaves `L`**, even though `bind` allocates `(L, 2d)` tensors. Adding `PART_LEAVES` to `cut()` and `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` in [v2_rung_fit.sh](../../scripts/v2_rung_fit.sh) prevents future OOM stalls.
4. **The `CAST` bottleneck on `cost` ([taskread.py](../../anvil/v2/taskread.py#L251,L268)):** `cost` is only 0.36% of unthinned data (1.24% thinned) and is a high-entropy multi-pick `set` task, yet failing `cost` withholds `pay` (12.1% of all decisions!) and `mode` from serving. Fixing the `set` loss (Finding 4A) is the fastest lever to clear `cost`—and if `cost` has many near-indifferent choices (e.g. which identical creatures to sacrifice/tap), plan to run the paired 1,000-game test (`--allow cost`) rather than letting `0.5 * prior_surprise_any` silently block all casting.
5. **Imitation bar vs. live-play covariate shift (and `priority` uncommon accuracy):** Even on Fit 1, `priority` passed the bar easily (`0.937` agree, `0.1712` surprise) while getting only **`0.578`** of non-pass (`uncommon`) plays right (`0.325` in `thin` 4k). In live games against the heuristic, a missed non-pass play or wrong combat choice compounds across turns (covariate shift). Run a **mid-run 200-game play smoke** on `r2` (around `iter-0008` or `iter-0012`) to catch gameplay loops/blunders early rather than waiting until `iter-0024`.
6. **Single seed (`seed=0, salt=0`) & value-head memorization before RL:** Comparing three budgets on one seed gives zero estimate of run-to-run variance. And because `r2` makes 14.5 passes over 11,520 games, check held-out value CE across checkpoints (don't assume `iter-0024`'s detached value head is un-overfit; keep the plan's separate fresh value fit before outcome RL).

---

## Changes Ranked by Worth for Cost

*Note on applying to `v2-rung-11520-r2`'s last state:* [v2_train.py](../../scripts/v2_train.py#L85-L95) enforces whole-recipe immutability on in-place resumes. Any recipe/loss change marked **"Can apply to `r2` (via branch)"** means branching from `r2`'s latest committed `iter-NNNN` (`model.pt`, and `opt.pt` where compatible) into a new run directory with explicit lineage, avoiding retraining from step 0.

| Rank | Change | Expected Worth | Cost | `r2` Last State vs. New Run |
|---:|---|---|---|---|
| **1** | **First-hour health gate:** online residual/spectral-norm/spread/bucketed-NLL telemetry + 160-game canary read at iter-1 & iter-2 (and every 4 iters). | Prevents 7-hour wasted runs; detects `r2` drift/overfitting live. | Very low (~60 LOC, ~1 min/canary). | **Apply to `r2` now** (canary reads on committed states; online logs on continuation/future runs). |
| **2** | **Exact any-order marginal `set` loss** (`-log sum_{j in R} p_j`) in `sources.py`. | Very high: removes `0.36–0.89` nats of pure label noise on `attack`, `cost`, `entity_set`, `scry`, `tuck`, `mode`, `target`; helps unlock `CAST`. | Trivial (~10 LOC, 0% FLOPs). | **Can apply to `r2`** (via branch; 100% weight-compatible). |
| **3** | **Decouple `value_head` grad clipping from policy/trunk** + fix loss normalization (`constant=value_constant=256`, `grad_clip=1.0`—or raise policy clip to `4.0` if keeping `constant=64`) + `beta2=0.95`. | High: stops value spikes (`5.0–6.4`) from corrupting policy updates; makes clipping a real outlier guard instead of 100% rescaling. | Trivial (~15 LOC, 0% FLOPs). | **Can apply to `r2`** (via branch; keep `constant=64` with split clip `4.0` to preserve `opt.pt` smoothly, or reset `opt.pt` at `constant=256`). |
| **4** | **Add LR decay (WSD anneal over final 15–20% steps) + decoupled `weight_decay=0.01–0.03` (2D+ matrices only) + late-checkpoint weight averaging (`average.py`).** | High: curbs Pre-LN weight drift, lowers convergence noise floor, reduces 14.5-pass overfitting on 11.5k games. | Very low (~20 LOC; `average.py` already exists). | **Can apply to `r2`** (anneal + WD branch over final ~16–20k steps + average last states; full WD benefit on new runs). |
| **5** | **Fix evaluation gates:** add macro-averaged task comparison to `taskread.level()`, fix `trained` count in `v2_fit_read.py`, implement bar condition 3 (v7 input gradient check). | High: prevents premature 23k precon cutoff caused by 74.5% `priority` weight; fixes broken `trained` counts under thinning. | Low (~45 LOC, eval-only). | **Apply immediately** (post-hoc on `r2` and all runs). |
| **6** | **Single-knob power-law thinning (`α=0.5`, capped upsampling or downsampling-only above `f_ref=0.02`) + deterministic pass sharding + pre-`encode` worker filtering.** | High for 23k/46k/precon: removes hand-tuned shares, stops wasting 55% of unique `priority` at 46k, lifts rare tasks, cuts worker CPU/IPC ~3.5×. | Low–moderate (~60 LOC). | **Worker pre-encode filter is drop-in**; **new sampling rule needs a new run** for clean 11.5k/23k/46k comparisons (or branch for testing). |
| **7** | **Trunk QK-Norm + balanced leaf norms + linear/additive pointer binding + zero `linear2.bias` + drop `place` from `pick_mem` on `set` tasks.** | Medium–high: eliminates Pre-LN attention instability at the source and removes nonlinear `bind` indirection on option↔card/combat pointers. | Low (~40 LOC, ~1–2% FLOPs), needs retrain. | **Needs a new run** (verify in a 4k–8k trial against `thin` before full 96k). |
| **8** | **Memory & precision hygiene:** add `PART_LEAVES` cap in `cut()`, set `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`, verify `bf16` vs `fp32` parity. | Medium: eliminates leaf-dense OOMs and guards against train/serve precision mismatch. | Trivial (~10 LOC). | **Apply to `r2` immediately** (no math/weight change). |
| **9** | **Multi-card decoder / structured card facts** (1-layer post-trunk `(mem, candidates)` cross-attention, or explicit `land/type/cmc` leaves). | Conditional: potentially high if `mulligan`/`attack`/`block`/`cost`/`zone_one` still plateau after items 2, 6, 7. | Moderate (arch/encoder change + retrain). | **Needs a new run** (defer until `r2` + items 2 & 7 show remaining bottlenecks). |

---

## Agreement and Differences with the Running Record (12-26, 19:15+)

After finalizing the findings above, I read [m14-running-record.md](../../docs/design/m14-running-record.md#L1190-L1217) (entries 12-26 19:15, 20:50, and 20:45).

### Where We Agree
* **Two-part diagnosis of Fit 1:** Both identify (1) trunk residual norm explosion (`45 → ~9,500`, already present at 8,000 steps, collapsing `mulligan` to ~0.66–0.70 across land counts) and (2) task imbalance (`priority` + `pay` ≈ 87% starving rare/medium tasks even once the trunk is healthy).
* **Init vs. LR:** Both conclude that lowering LR / extending warmup (`1e-4`, `1000`) was the main early stabilizer while keeping separate `1/sqrt(2*n_layers)`-scaled trunk layers is clean hygiene that reduces residual norms (`118 → 42–45`).
* **14.5-pass overfitting risk:** Both highlight that thinning multiplies pass counts on 11,520 games to ~15 passes (vs ~4 on 46,080) and risks memorizing rare tasks on the smallest budget.
* **Early probe blindness:** Both note that a simple-rule task like `mulligan` should have been checked early (the record notes even the pilot had `mulligan` at the prior and nothing was made of it).

### Where We Differ or Add Material Points
1. **Whether the trunk is "cured" for 96,000 steps:** The record treats `lr=1e-4, warmup=1000` + scaled init as a cure based on 4k–8k step trials. Our check of `figures.md` and `grad_norms.jsonl` shows spectral norms (`3.4 → 4.8`, `1.2 → 1.8`), residual norms (`37 → 45.5`), and trunk policy grad norms (`0.9 → 1.7–2.0`) are already climbing by 4k–8k steps. Without weight decay, LR decay, or QK-norm, stability over 96,000 steps is **not yet established**.
2. **Evidence on capacity/inputs vs. loss/pointer friction:** The record's 800-step mulligan-only control (`88.9%` at `lr=1e-4`) is strong evidence that `V2Net` *can* decode "is this a land?" from Qwen3 `card_text` and count lands when trained exclusively on mulligans—confirming structured card features are **not** a hard prerequisite (supporting our recommendation to defer them to Rank 9). However, the record misses the **ordered-CE `set` loss bug** (`sources.py:153`), which actively harms multi-card tasks (`attack`, `cost`, `entity_set`, `scry`) and directly blocks `pay`/`mode` via `CAST`, as well as nonlinear `bind` pointer friction in multi-task training.
3. **Hidden defects still running in `v2-rung-11520-r2` and the budget gate:** The record does not catch (a) global `grad_clip=1.0` at `constant=64` coupling detached `value_head` spikes (`5.0–6.4`) into policy gradients, (b) `taskread.level()` being 74.5% `priority` (86.7% `priority+pay`) and able to misread 23k vs 46k as "level", (c) Bernoulli thinning skipping 55% of `priority` at 46k while wasting ~3.5× worker CPU/IPC before discarding and breaking `v2_fit_read.py`'s `trained` count, or (d) `cut()` still lacking a leaf-count bound `PART_LEAVES` after the `tokens -> bind -> gelu` read OOM.
4. **Best early canary:** The record focuses on `mulligan` as the missed early check. Because unthinned `mulligan` stayed flat through 8k steps even in healthy `lr1-init-on`, **detached held-out `value` CE** (`0.689` vs `0.630`/`0.598`—and flat `2.76` in `run.log` at 19.5 min) is an even cleaner, faster trunk-collapse detector, with `mulligan` + macro surprise ratio paired beside it to catch task starvation.
