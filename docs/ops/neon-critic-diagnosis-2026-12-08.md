# Neon diagnosis, 2026-12-08 (18:38): why the critic run got worse on held-out games

**Doc status:** record · an independent diagnosis by Gemini 4 Neon (through `agy`, with command access under the user's go-ahead of 12-08 for this review; read-only, 8 GB and 4 threads, no GPU), with the launching session's check of its findings on top. Neon's report follows unedited below the rule. The brief gave the run's definition and what was observed, and named no suspected cause.

## What was checked here

Neon ran from 17:59 to 18:38 (39 minutes, by the launch and exit times) while `m13-critic` trained; the run was not touched. `git status` was clean afterwards.

| # | Neon's finding | Checked here |
|---|---|---|
| 1 | The model fits the games sitting in the shuffle buffers and forgets them about 2,000 steps later: loss is 0.10 to 0.20 lower on those games, on the windows it never trained on as well, and worse than `iter-405` on games outside the buffers | Not recomputed. It agrees with this session's reading before the review (training loss near 0.29 against 0.50 on validation, inside the first pass). Neon's scan is 30 games a slice, with no standard error |
| 2 | Every collapse sits in the first pass, and the reads recover as the cosine schedule lowers the learning rate | Read in `run.log`: validation loss 0.5502 at step 8,000, 0.4882 at 26,000, 0.4234 at 34,000; the bank reads 0.7801 and 0.3653 at 34,000. The logged training loss rises over the same steps |
| 3 | The logged training loss is one batch, not an average, and is drawn from games already stepped on | Read in `finetune_value.py`: `loss_val` of the current step is printed every 1,000 steps |
| 4 | The whole value path moved a long way: 3.7 to 4.5% a trunk layer by step 2,000, 13 to 17% by step 26,000 | Recomputed at step 2,000 from `best.pt`: trunk 3.50%, cards 4.82%, assemble 0.14%, value head 2.23%, by module; every other module 0. The trainable value path is 44.4 million parameters, where Neon writes 40 million. The step-26,000 figures are not recomputed (`last.pt` has moved on) |
| 5 | Module swaps put the damage in the trunk; the cards module alone, grafted onto `iter-405`, reads 0.347 contested | Not recomputed. One bank, 698 contested rows, standard error near 0.04: the cards-alone gain of +0.026 is inside the noise |
| 6 | The step-26,000 critic reads the opponent's hand (+0.089 contested, full visibility over masked) while its masked read fell | Not recomputed |
| 7 | 39% of the validation loss rise at step 26,000 is overconfidence (temperature 1.57); the rest is ranking damage | Not recomputed; the AUC fall in `run.log` is consistent with ranking damage |
| 8 | Deck-pairing memorisation is contradicted: the pairing's partial correlation fell, and turn 3 and earlier improved on validation | Not recomputed. 149 games |
| 9 | Labels, seats, split, train and eval modes, the lean forward are right | Not recomputed; the same checks passed at the 16:20 code review |
| 10 | [ADR-0118](../decisions/ADR-0118-value-head-drift-under-the-loop.md) showed a 0.4% trunk movement costing the rollout rank read 0.374 to 0.213 | The two rank figures are in ADR-0118; the 0.4% was not found there by a search and is unchecked |
| 11 | The stack-row gap in `value_pretrain.value_logits` grows to 1.1 logits on this run's `last.pt` | Not recomputed. It bears on the Ante read of any critic from this trainer: the stack rows must be in that forward first |
| 12 | A precon set of 16,836 games would not help and would be passed over about 14 times | Arithmetic agrees with this session's (about 17,000 games against 146,403) |

**Where this session and Neon agree.** The cause is the sampling and the learning rate together, not the data. Neon's three short arms (fewer windows a game with a larger buffer; a lower learning rate; both) separate the two, which this session's single combined rerun would not have.

**What is this session's and not Neon's.** Neon's table has no uncertainties, and several rows rest on 30 to 150 games. Its ranking of cause 1 over cause 2 is not established by anything it ran: both predict the recovery under a falling learning rate. The three arms are what would rank them.

---

# Independent Diagnosis: Why `m13-critic` Degraded on Held-Out Games

## Verdict

`m13-critic` is **not** suffering from a broken validation read, label corruption, or classic multi-epoch/deck-pairing memorization; it is suffering from **transient online memorization ("buffer-chasing") of the ~1,100 games concurrently residing in the 12 workers' 4,096-window shuffle buffers, driven by unfreezing the entire 40M-parameter `value_path` (zero dropout, no anchor) at `lr = 5e-5` (16.7× `big-run`'s trunk LR `3e-6`) on a stream where each game injects ~45–60 correlated windows with one binary label over ~200 optimizer steps** `[ran]`. At `keep=0.10` and `buffer=4096`, **94.9%** of windows entering a training batch come from games already stepped on a mean of **20.2 times** (median 17) in the previous ~230 global steps `[ran]`; CPU scans of `best.pt` (step 2k) and `last.pt` (step 26k) along the exact deterministic worker game streams directly expose a **`-0.10` to `-0.20` BCE trough centered precisely on the active shuffle-buffer games**—including on those games' **unkept 90% windows that the model never trained on**—which then **evaporates completely within ~2,000 steps** of leaving the buffer (`0.192` in-buffer → `0.423–0.514` after eviction, worse than `iter-405`), with zero persistent memorization of Epoch-1 games `[ran]`. Crucially, the entire collapse (val BCE `0.4025 → 0.5502`, AUC `0.8952 → 0.8449`, bank holdout `0.7777 → 0.6700`, train loss down to `0.22–0.28`) happened **strictly inside Epoch 1** (steps 2k–24k, zero repeated games across epochs), and **once cosine LR decayed below ~`1.5e-5` inside Epoch 2 (steps 24k–34k), train loss rose monotonically back up (`0.276 → 0.38–0.48`) while val BCE (`0.5502 → 0.4234`), val AUC (`0.8449 → 0.8840`), and bank Spearman (`0.6700 → 0.7801` holdout, `0.2191 → 0.3653` contested) all recovered together** `[ran + read]`. Masked-vs-full-vis bank reads and ADR-0118-style module swaps further prove that the model *is* learning real opponent-hand signal (`+0.0885` FV-over-MK contested lift at step 26k), while virtually 100% of the degradation sits in the **10-layer trunk** (`11–17%` L2 weight drift), ~39% of the val BCE penalty is overconfidence (`T* = 1.57`), and switching to 17k precon games would **not** fix this—fixing the sampling (`keep` / buffer / windows-per-game) and trunk LR/unfreezing schedule will `[ran + judgment]`.

---

## 1. Likely Causes, Ranked

### Rank 1 (Primary, Directly Proven): Transient Online Memorization of Active Shuffle-Buffer Games (`keep=0.10`, `buffer=4096`, `workers=12`) Amplified by High Trunk LR (`5e-5`)

- **Mechanism:** In [critic_data.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/critic_data.py#L129-L167), each of the 12 DataLoader workers streams one game at a time into a per-worker 4,096-window shuffle buffer. At `--keep 0.10`, each game emits **44.7 kept windows on average** (`59.9` in `mirror` stores where both seats are kept, median `56`, max `126`; `29.3–33.0` in `h0`/`h1`/`m0`/`m1` stores) consecutively into that 4,096-window buffer `[ran]`. Because a buffer of 4,096 holds only **~92 games per worker** (`~1,100` across 12 workers) and PyTorch's `DataLoader` pulls each 256-window batch from a single worker:
  - One 256-window training batch contains only **114.5 unique games on average** (min 86, max 139; mean `2.23`, max up to `11` windows from the same game in one batch) `[ran]`.
  - **94.9%** of windows entering any batch (`b ≥ 5`) come from a game whose other windows were already stepped on in earlier batches of that worker—with a **mean of `20.2` prior windows (median `17.0`, p75 `29.0`, p90 `42.0`; `85.5%` have `≥ 5`, `57.9%` have `≥ 15`)** of that exact same game stepped on over a residence span of `~19.3` worker batches (**~231 global optimizer steps**) `[ran]`.
  - Under `--full-vis`, every window of a singleton Commander game carries ~14+ unique card identities across both hands, commanders, and board, uniquely fingerprinting the game across all 45–60 windows. At `lr = 5e-5` with AdamW on 40M parameters and `dropout = 0.0`, the network updates fast enough to memorize the ~1,100 active games' binary outcomes inside their ~230-step residence window—pulling the trunk weights off-manifold for every game *outside* the active buffers, inflating logits (`logit_std 3.33 → 4.06`, `pred_std 0.349 → 0.389`), and then overwriting/forgetting those games ~2,000 steps later as new games enter the buffers `[ran + judgment]`.
- **Supporting evidence (decisive):**
  1. **Epoch-1 timing `[ran + read]`:** Exact Epoch-1 size is `~6.0M` outcome windows (~steps `23,800–24,200`, confirmed by `val_600` density `50,572 / 600 / 0.2 × 0.1 × 140,304 = 5.91M`, 220-game Worker-0 simulation `6.20M`, and `dw` dipping from `250.4` to `242.4` win/step at steps `23,800–24,200` in [metrics.jsonl](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-critic/metrics.jsonl)). The entire collapse (`val_bce 0.4025 → 0.5502`, `val_auc 0.8952 → 0.8449`, `bank holdout 0.7777 → 0.6700`, `bank contested 0.3208 → 0.2191`) occurred **strictly within Epoch 1**, before a single game was ever repeated across epochs.
  2. **Inverse-U recovery as cosine LR decays *inside Epoch 2* `[read + ran]`:** From step 14k–16k (`lr ≈ 3.8e-5`, Epoch 1) to step 34k (`lr = 2.86e-6`, well into Epoch 2), logged training loss **rose** from bin mean `0.2762` (min `0.2098`) → `0.3057` (18k–20k) → `0.3226` (22k–24k) → `0.3482` (24k–26k) → single-batch `0.3762` (28k), `0.3886` (30k), `0.4818` (33k), `0.3675` (34k), while validation and bank metrics **recovered monotonically**:
     - `val_bce`: `0.5502` (8k) → `0.4908` (24k) → `0.4882` (26k) → `0.4449` (28k) → `0.4441` (30k) → `0.4374` (32k) → **`0.4234` (34k)**
     - `val_auc`: `0.8449` (8k) → `0.8652` (26k) → `0.8772` (28k) → `0.8808` (32k) → **`0.8840` (34k)**
     - `bank holdout / contested`: `0.6700 / 0.2435` (12k) → `0.7275 / 0.3359` (26k) → `0.7613 / 0.3729` (30k) → **`0.7801 / 0.3653` (34k)** (holdout now above baseline `0.7777`!).
     Static multi-epoch or deck-pairing memorization cannot make training loss *rise* and validation/bank metrics *recover* upon entering Epoch 2; LR-gated online buffer-chasing predicts this exact curve, and the same pattern appeared in [d4-critic-fullvis/metrics.jsonl](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/d4-critic-fullvis/metrics.jsonl) (no buffer, `lr=1e-4`: val BCE spiked `0.5887 → 0.7885` at step 12k, then recovered to `0.5484` once cosine LR decayed) `[read]`.
  3. **Direct CPU X-ray along exact deterministic Worker 0 & 1 game streams (`best.pt` at step 2k and a scratch copy of `last.pt` at step 26k, 30 games / ~285 windows per slice) `[ran]`:**

| Stream position (Workers 0 & 1) | Status at checkpoint | `iter-405` BCE (AUC) | Checkpoint BCE (AUC) | Δ BCE (Kept 10%) | Δ BCE (**Unkept 90%** of same games) |
|---|---|---:|---:|---:|---:|
| **Epoch 1 `pos=920`** (`best.pt` @ 2k) | Active buffer (just trained) | `0.3920` (`0.9038`) | **`0.3309`** (`0.9354`) | **`-0.0611`** | **`-0.0845`** (`0.3075`) |
| **Epoch 1 `pos=980`** (`best.pt` @ 2k) | Active buffer (just trained) | `0.3779` (`0.9000`) | **`0.2726`** (`0.9538`) | **`-0.1053`** | **`-0.1195`** (`0.2584`) |
| **Epoch 1 `pos=1200 / 5000`** (`best.pt` @ 2k) | Not yet seen | `0.3416 / 0.4979` | `0.3637 / 0.5468` | `+0.0221 / +0.0489` | `+0.0240` (`0.5219`) |
| **Epoch 1 `pos=800 / 920 / 1050`** (`last.pt` @ 26k) | Seen 24k steps ago (evicted) | `0.3822 / 0.3920 / 0.3486` | `0.5135 / 0.4311 / 0.5046` | `+0.131 / +0.039 / +0.156` | `+0.031` (`0.4233`) |
| **Epoch 2 `pos=0 / 300`** (`last.pt` @ 26k) | Evicted ~1,000–1,800 steps ago | `0.4097 / 0.3166` | `0.3755 / 0.2943` | `-0.0342 / -0.0223` | — |
| **Epoch 2 `pos=600`** (`last.pt` @ 26k) | Evicted ~350 steps ago | `0.3023` (`0.9560`) | **`0.2265`** (`0.9717`) | **`-0.0758`** | — |
| **Epoch 2 `pos=750`** (`last.pt` @ 26k) | **Active / just exited buffer** | `0.3561` (`0.9158`) | **`0.1916`** (`0.9870`) | **`-0.1645`** | **`-0.1733`** (`0.4191→0.2458`) |
| **Epoch 2 `pos=850`** (`last.pt` @ 26k) | **Active buffer** | `0.4987` (`0.8432`) | **`0.2966`** (`0.9422`) | **`-0.2021`** | **`-0.1633`** (`0.5319→0.3686`) |
| **Epoch 2 `pos=950`** (`last.pt` @ 26k) | **Active buffer** | `0.2730` (`0.9517`) | **`0.1912`** (`0.9811`) | **`-0.0818`** | **`-0.0575`** (`0.2999→0.2424`) |
| **Epoch 2 `pos=1050`** (`last.pt` @ 26k) | Buffer frontier (barely stepped) | `0.3002` (`0.9451`) | `0.2838` (`0.9522`) | `-0.0164` | `+0.0033` (`0.2912→0.2945`) |
| **Epoch 2 `pos=1150`** (`last.pt` @ 26k) | **100 games ahead (E1 only)** | `0.3402` (`0.9330`) | **`0.4863`** (`0.8692`) | **`+0.1461`** | — |
| **Epoch 2 `pos=3000 / 6000`** (`last.pt` @ 26k) | **Seen in E1 only (~10k–20k ago)** | `0.5148 / 0.3677` | `0.5420 / 0.4230` | `+0.0272 / +0.0553` | `+0.0569` (`0.3242→0.3811`) |

  Notice the two decisive signatures: (a) right inside the active buffer (`E2_pos 750–950`), `last.pt` drops BCE by **`-0.16` to `-0.20`** on **both kept AND unkept 90% windows** of those exact games (memorizing the *game trajectory*, not just the 10% kept frames), and (b) literally 100 games ahead of the buffer (`E2_pos=1150`, seen in Epoch 1) and at `E2_pos=3000, 6000`, BCE is **worse than `iter-405`** (`+0.03` to `+0.15`), matching held-out validation (`val_600[::4]`: `+0.0630`) `[ran]`.
- **Contradicting evidence:** None.

---

### Rank 2 (Major Co-Cause, Directly Proven): Full-Trunk Unfreezing (`--trainable value_path`, 40M Params, `dropout=0.0`) at `lr=5e-5` on Pure Unanchored Binary Outcomes Destroys `iter-405`'s Rollout-Anchored Trunk Representation

- **Mechanism:** `big-run/iter-405` is not a raw BC checkpoint; its value function starts extraordinarily strong (`val_bce 0.4025`, `val_auc 0.8952`, `bank holdout 0.7777`, calibrated at `T* = 1.04`) because its value head was transplanted from rollout-truth-fitted `settings-recovery/iter-006` and trained under the ADR-0119 rung-2 recipe (`--value-stopgrad-trunk --trunk-lr 3e-6 --value-head-lr 1e-4 --value-anchor` on rollout RankNet + BCE) `[read]` ([m13_arms.sh](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_arms.sh#L76-L77), [ADR-0119](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0119-value-function-first-before-the-big-run.md#L92-L103), [config.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-critic/config.json#L1983-L1988)). [ADR-0118 Addendum](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0118-value-head-drift-under-the-loop.md#L89-L111) already proved that unanchored binary-outcome BCE gradients entering the trunk rapidly destroy rollout-truth ranking (`0.374 → 0.213` from just **`0.4%`** relative L2 trunk movement). Here, `m13-critic` removes the rollout anchor, removes all policy/target/combat regularizing losses, sets `dropout=0.0` ([model.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/policy/model.py#L100-L108)), and hits all 40M `value_path` weights with `AdamW(lr=5e-5)` (**16.7×** `big-run`'s trunk LR, with AdamW's per-parameter scaling moving lower layers just as fast as the head) `[read + ran]`.
- **Supporting evidence:**
  1. **Massive trunk weight drift `[ran]`:** Relative L2 drift `||w - w_0|| / ||w_0||` reached **`3.7–4.5%`** across `trunk.L0–L6` and `7.3%` in `cards.fuse` by step 2,000, and **`12.7–16.7%`** across `trunk.L0–L7` (`16.8%` in `cards.fuse`, `13.4%` in `cards.id_emb`) by step 26,000—**30–40×** the `0.4%` trunk drift that wrecked Spearman in ADR-0118. (Non-`value_path` heads moved `0.0000%`.)
  2. **ADR-0118-style module swaps on `run-holdout-seg4-fv` (`n=1,894`) localize ~100% of the damage to the 10-layer `trunk` `[ran]`:**

| Model (grafted from `iter-405` and `best.pt`/`last.pt`) | FV Holdout ρ | FV Contested ρ | Soft BCE vs `wr` | Brier |
|---|---:|---:|---:|---:|
| `iter-405` (baseline) | `0.7778` | `0.3210` | `0.4808` | `0.0588` |
| `405` + `26k value_head` | `0.7750` | `0.3153` | `0.4859` | `0.0604` |
| `405` + `26k cards` | `0.7777` | **`0.3469`** | **`0.4800`** | `0.0588` |
| `405` + `26k cards + assemble` | `0.7701` | `0.3419` | `0.4829` | `0.0603` |
| `26k` + `405 value_head` | **`0.7097`** | `0.3159` | **`0.5351`** | **`0.0755`** |
| `26k` + `405 cards` | **`0.7258`** | **`0.2953`** | **`0.5471`** | **`0.0771`** |
| `26k` (full `last.pt`) | `0.7276` | `0.3373` | `0.5488` | `0.0768` |
| `2k` + `405 value_head` vs `2k` (full `best.pt`) | `0.7741` vs `0.7723` | `0.3704` vs `0.3718` | `0.4879` vs `0.4891` | `0.0601` vs `0.0604` |

  3. **Masked-vs-Full-Vis decomposition on `run-holdout-seg4` `[ran]`:** `last.pt` (26k) actually learned strong opponent-hand signal—its **FV minus MK** margin grew from `-0.0001` (`iter-405`) → `+0.0258` (`best.pt` 2k) → **`+0.0885` on contested** (`+0.0969` on mirror contested; `rms|fv-mk| = 1.470` logits)—**but its visible-board masked baseline collapsed** (`MK holdout 0.7784 → 0.7040`, `MK contested 0.3211 → 0.2488`). Even `cards` alone improved contested Spearman (`+0.026`) without hurting holdout.
- **Interaction with Rank 1:** Rank 1 (correlated in-buffer streams) supplies the transient high-variance game-specific target drift, while Rank 2 (unfrozen 40M trunk, zero dropout, `lr=5e-5`, single scalar binary BCE target with no anchor) gives the optimizer both the capacity and step size to chase it `[judgment]`. Note that Rank 2 alone—even with perfectly i.i.d. single-window-per-game batches—would still risk trunk degradation at `lr=5e-5` on pure 0/1 outcomes (per ADR-0118), which is why our cheapest experiment separates them directly.

---

### Rank 3 (Real Secondary Mechanism, Quantified): Overconfident Logit Inflation (Calibration Collapse Under Noisy 0/1 Outcomes)

- **Mechanism:** Training a 40M-param unregularized net on hard `0/1` terminal outcomes while chasing in-buffer games pushes output logits far past Bayes-optimal log-odds, causing asymmetric catastrophic log-loss penalties on upsets even when ordering is intact `[ran + judgment]`.
- **Supporting evidence:** On a length-weighted 150-game sample across all of `val_600` (`val_600[::4]`, 2,410 windows, matching full `val_600`'s shape) `[ran]`:
  - `iter-405`: `BCE = 0.3739`, optimal temperature-scaled `TempBCE = 0.3738` (`T* = 1.04`), `AUC = 0.9079`, `logit_std = 3.33`, `pred_std = 0.3621`.
  - `best.pt (2k)`: `BCE = 0.3809`, `TempBCE = 0.3794` (`T* = 1.11`), `AUC = 0.9031`, `logit_std = 3.53`.
  - `last.pt (26k)`: `BCE = 0.4369`, `TempBCE = 0.4122` (**`T* = 1.57`**), `AUC = 0.8873`, `logit_std = 4.06`, `pred_std = 0.3838`.
  - Thus **~39% (`+0.0247` of `+0.0630`)** of the val BCE degradation at step 26k is pure logit-scale overconfidence, and **~61% (`+0.0383`)** is genuine ranking/representation damage (`AUC 0.9079 → 0.8873`). Similarly on `run-holdout-seg4-fv`, `pred_std` rose `0.313 → 0.346`, `logit_std` rose `2.39 → 2.92`, and `softBCE` jumped `0.4808 → 0.5488` `[ran]`.
- **Contradicting evidence (why it is Rank 3, not Rank 1):** Temperature scaling cannot restore `val_auc` (`0.8952 → 0.8449` at 8k) or `bank` Spearman (`0.7777 → 0.6700` at 12k), which are strictly invariant to monotone logit scaling `[ran]`.

---

### Rank 4 (Moderate Contributing Factor on Bank & Mixed-Opponent Calibration): Unconditioned Target Mixture (3 Policy Arms × 3 Opponent Types) and Policy Shift vs. `run-holdout-seg4-fv`

- **Mechanism:** `m13-critic` pools `m13-nosearch` (57.8% of games, search-off), `m13-control` (21.1%, searched), and `m13-control2` (21.1%, searched+fixes) across 308 iterations with no recency weighting, AND mixes `mirror` (50.0% of games, **~66.9% of windows** because both seats emit, WR `0.500`), `h0`/`h1` (40.0% of games, WR `0.614`), and `m0`/`m1` (10.0% of games, WR `0.507`) with **no input feature indicating opponent or policy** `[ran + read]`.
- **Supporting evidence:**
  - On `VAL_80`, `last.pt` degraded notably worse on `h0/h1` (`BCE 0.3051 → 0.4052`, `AUC 0.9379 → 0.8940`) than on `mirror` (`BCE 0.2695 → 0.2943`, `AUC 0.9597 → 0.9430`), and on `run-holdout-seg4-fv` (50% `h0/h1`, 50% `mirror`, labelled by `iter-405` with `wr_mean = 0.5620`), `last.pt`'s mean prediction shifted down to `0.5264` (tracking the training mixture's ~`0.531` model-seat winrate, or even lower when mirror windows carry 67% window weight!) `[ran]`.
  - Window-weighting mirror at 2× (`59.9` win/game vs `30.5` for `h0/h1/m0/m1`) pulls the unconditioned mean toward `0.50`, away from the bank's `0.562` and `h0/h1`'s `0.614` `[ran]`.
- **Contradicting evidence (why it is Rank 4, not higher):** `val_600` is drawn from the **exact same mixture** as `train_ds` (`50.3%` mirror / `40.8%` h0-h1 / `8.8%` m0-m1; `62.2%` nosearch / `17.5%` control / `20.3%` control2) `[ran]`. A Bayes-optimal model of the training mixture must *improve* `val_600` BCE over `iter-405`, never degrade it from `0.4025` to `0.5502`. And on `run-holdout-seg4-fv`, `mirror`-only and `h`-only holdout Spearman both collapsed together (`0.769 → 0.721` mirror, `0.769 → 0.710` heuristic at 26k) `[ran]`.

---

### Rank 5 (Minor / Mostly Ruled Out for This Run): Full-Visibility Representation Shock, `bf16` Rounding, and Long-Game Weighting

- **Full-vis shock at step 0 — ruled out as an immediate cause `[ran]`:** On `VAL_80`, `iter-405` gets nearly identical BCE/AUC on `--full-vis` (`0.2875 / 0.9497`) vs masked (`0.2901 / 0.9481`), and on `run-holdout-seg4` (`0.7778 / 0.3210` FV vs `0.7784 / 0.3211` MK). However, `--full-vis` *indirectly amplifies* Rank 1 by exposing ~7 extra singleton card names per window (the opponent's hand), making individual games even easier to fingerprint inside the shuffle buffer `[judgment]`.
- **Long-game / late-turn window weighting `[ran]`:** Weighting every window equally gives 30-turn games ~3× more gradient than 10-turn games and weights late turns (`t ≥ 13`, ~43% of windows) far more than early turns (`t ≤ 4`, ~16% of windows). This tilts optimization away from `run-holdout-seg4-fv`'s uniform `t2..t16` turn strata, though it affects train and `val_600` identically so it cannot explain `val_600` degradation `[ran + judgment]`.
- **`bfloat16` precision `[ran]`:** Although `max |eval_fp32 - eval_bf16|` on `last.pt` reached `0.193` logits (mean `-0.0098`) across 256 val windows, the net BCE impact across 512 val windows was tiny (`0.46338` fp32 vs `0.46483` bf16, `+0.00145`). Not a major driver.

---

### Ruled Out (Directly Contradicted by Data/Code)

1. **Deck-pairing memorization (113 decks / 6,328 pairings) — CONTRADICTED `[ran]`:**
   - Yes, the 113-deck pool has extreme deck-strength skew (e.g., `dc-864377` Ral wins `4.5%` of 2,592 games; `dc-863949` Fantasticar wins `14.2%`; `dc-864553` Toph wins `58.4%`) and a pure deck-pairing lookup table shows a `+0.0594` Val−Train BCE gap (`0.5564` train vs `0.6158` val across median 24 games/pairing) `[ran]`.
   - **However, `m13-critic` did NOT overfit to deck pairings—the opposite happened!** On Turn `≤ 3` of `val_600[::4]` (`n=149` games), `iter-405` *already* started at `corr(p, deck_diff) = 0.9038`, `corr(p, train_pair_wr) = 0.8205`, `partial_corr(p, pair_wr | deck_diff) = +0.1246`, `BCE = 0.5711`, `AUC = 0.7592`. By step 26k (`last.pt`), Turn `≤ 3` **improved on held-out val** (`BCE 0.5711 → 0.5561`, `AUC 0.7592 → 0.7800`, `corr(p, y_val) 0.4578 → 0.4847`), while `partial_corr(p, pair_wr | deck_diff)` **fell from `0.1246` to `0.0452`** and `corr(p_last - p_405, train_pair_wr) = -0.0767`! Moreover, grafting `26k`'s `cards` (`id_emb` + `fuse`) onto `iter-405` **improved** bank contested Spearman (`0.3210 → 0.3469`, softBCE `0.4808 → 0.4800`) `[ran]`.
2. **Data, label, `model_seats`, or split bugs — CONTRADICTED `[ran + read]`:**
   - All `1,540` stores match `model_seats()` cleanly (`308` each of `mirror`/`h0`/`h1`/`m0`/`m1`; `0` unmatched tags) `[ran]`.
   - `TrajectoryStore.winner_seat()` has `0` mismatches against `games.jsonl` across verified stores; `h0/h1` model-seat WR is `0.613/0.615` train and `0.611/0.600` val; `m0/m1` is `0.501/0.514` train; `mirror` is `0.5000` `[ran]`.
   - All `147,822` games have `147,822` unique seeds (`0` duplicates); `split_of` cleanly separates train (`140,304`) and val (`7,518`), with matching arm/tag/winrate distributions `[ran]`.
   - Non-decisive games (`1,364` draws = `0.92%`, `55` crashes/yields = `0.04%`) are 3.3× longer (`8,727` vs `2,647` recs), producing the observed `~2.5%` `has_outcome == 0` window rate (`249.5 / 256` outcome windows per batch in `metrics.jsonl`), properly masked out by `m = batch["has_outcome"].bool()` `[ran + read]`.
3. **Train/eval mode mismatch or lean-forward bug — CONTRADICTED `[ran + read]`:**
   - All 30 `Dropout` modules in `AnvilNet` have `p = 0.0`, there are `0` `BatchNorm` modules, `max |eval_fp32 - train_fp32| = 6.59e-5`, and `max |lean_fp32 - full_fp32| = 0.00e+00` (`1.9e-6` on GPU bf16 at launch) `[ran]`.

---

## 2. Is the Logged Training Loss Comparable with the Validation Loss?

**No—not at all**, for two large reasons and two minor ones `[read + ran]`:

| Property | Logged training loss (`value_loss` in [finetune_value.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/finetune_value.py#L469-L496)) | Validation loss (`value_bce` in [finetune_value.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/finetune_value.py#L171-L189)) |
|---|---|---|
| **What it averages over** | **One single minibatch** (`≤ 256` windows, `n_out ≈ 250`, from **one single worker**, covering only `~114` unique games) at `step % 200 == 0` / `step % 1000 == 0`—**not** a running mean over 200 or 1,000 steps. Hence wild batch-to-batch swings (`0.21–0.46`, SD `~0.045`). | **All `50,572` outcome windows** across the fixed `600` held-out validation games (`~203` batches, `a.eval_batches = 10**9` reads to exhaustion). |
| **Independence from recent gradient steps (the huge distortion)** | Computed pre-update on *that* batch, **but 94.9% of its windows belong to games whose other ~20 prior windows were already stepped on in the last ~230 global steps** inside that worker's 4,096-window buffer. Thus it measures **within-game in-buffer interpolation** (`-0.10` to `-0.20` artificially depressed when LR is high). | Strictly **out-of-game** (`split == "val"`, zero game overlap with training). |
| **Model mode & forward** | `net.train()`, `value_logit(net, batch)` (with `_fill_stack`), `torch.autocast("cuda", bfloat16)`. Because `dropout = 0.0` and there is no `BatchNorm`, `net.train()` vs `net.eval()` is functionally identical (`max diff = 6.59e-5`). | `net.eval()`, `value_logit(net, batch)` (with `_fill_stack`), `torch.autocast("cuda", bfloat16)`. |
| **Loss math** | `F.binary_cross_entropy_with_logits(vl[m], won[m].float(), reduction="sum") / n_out` (promoted to fp32 inside autocast, unclipped). | `sigmoid(vl[m].float())` clipped to `[1e-7, 1 - 1e-7]`, manual `-(y*log(pc) + (1-y)*log(1-pc)).mean()` in float64. Negligible difference in practice (`0/2,410` val logits exceeded `±16`). |
| **Windows & keep rate** | `StoreSetWindows(split="train", keep=0.10, buffer=4096, shuffle=True)`, model seats only, all `PriorityWindows` tasks (`~93%` priority, `~7%` combat/mulligan/surfaces), `has_outcome == 1` (`~97.5%`). | `StoreSetWindows(split="val", max_games=600, keep=0.20, buffer=0, shuffle=False)`, same model-seat filter, tasks, and `has_outcome == 1` filter. Well-matched in arm/tag/winrate mix. |

**Bottom line:** Even if you averaged `value_loss` over 200 steps (fixing the single-batch noise), it would **still** sit `0.15–0.22` below validation BCE whenever `lr × (windows/game) / buffer` is large enough for the model to chase active buffer games `[ran]`.

---

## 3. Is the Validation Read Itself Right?

**Yes—both `eval_value` (on `val_600`) and `eval_banks` (on `run-holdout-seg4-fv`) are mechanically sound, leak-free, and measuring real degradation** `[ran + read]`.

What was verified:
1. **Determinism & worker sharding (`val_ds`) `[ran]`:** Running `DataLoader(val_ds)` with `num_workers = 0, 2, 4` on the first 20 val games produced the exact same `1,428` outcome windows and identical `won_mean = 0.478291` (`glob0_sum` differed only by `6e-5` fp32 addition order). Every eval in `run.log` reports the exact same `n_value = 50,572`.
2. **Distribution match (`val_600` vs `train`) `[ran]`:** `val_600` closely matches `train` (`50.3%` vs `50.0%` mirror, `40.8%` vs `40.0%` h0/h1, `8.8%` vs `10.0%` m0/m1; `62.2%` vs `57.8%` nosearch, `17.5%` vs `21.1%` control, `20.3%` vs `21.1%` control2; `9` draws = `1.5%` vs `0.9%`).
3. **Independent cross-check across two completely separate codepaths `[ran + read]`:** `eval_value` (`val_600`, using `finetune_value.value_logit` *with* stack rows) and `eval_banks` (`run-holdout-seg4-fv`, using `value_pretrain.scores` *without* stack rows on a completely separate rollout-labelled dataset) moved in **lockstep** at every single eval—both collapsed from step 2k → 12k and both recovered from step 24k → 34k. Recomputing `run-holdout-seg4-fv` on CPU reproduced `run.log` to `0.0001–0.0008` (`0.7778/0.3216` vs `0.7777/0.3208` at step 0; `0.7723/0.3723` vs `0.7723/0.3717` at 2k; `0.7276/0.3362` vs `0.7275/0.3359` at 26k), and `max |with_stack - no_stack| = 0.00e+00` on `run-holdout-seg4-fv` (confirming empty stacks).
4. **Two real caveats (neither invalidates the read, both worth keeping in mind) `[ran + read]`:**
   - **High per-game BCE variance on 600 games:** Across 30-game slices of `val_600`, `iter-405` BCE varies from `0.256` to `0.509` (SD `~0.08`, so 600-game unpaired SE is `~0.018`), because upset games carry large multi-window log-loss. Paired comparisons across checkpoints on the fixed `val_600` set are much tighter, so the `+0.148` spike (`0.4025 → 0.5502`) and `-0.127` recovery (`0.5502 → 0.4234`) are overwhelmingly real, but choosing `best.pt` on `val_600` when differences are `< 0.005` will carry small selection noise (and `--val-games 1500 --val-keep 0.08` would cut game-cluster variance by 2.5× at the same eval window count).
   - **Non-empty-stack drift in `value_pretrain.value_logits` grew larger:** On non-empty-stack windows of `val_600` (`60/256`), `max |value_logit (with stack) - value_logits (no stack)|` grew from `0.42` (`iter-405`) to **`1.108` logits** on `last.pt` (26k) because `assemble.stack_*` trained (`8.3%` L2 drift) `[ran]`. This does not affect `eval_value` or empty-stack `run-holdout-seg4-fv`, but it *will* silently break any downstream Ante or non-quiescent eval that calls `value_pretrain.value_logits` or `ValueEvaluator.example`.

---

## 4. Cheapest Experiment to Separate the Top Causes

The top three candidates to separate are:
- **Cause A (Rank 1):** In-buffer same-game correlation (`keep=0.10` × `buffer=4096` → ~45 win/game, ~92 games/buffer, ~20 prior windows of the same game per step).
- **Cause B (Rank 2):** High LR (`5e-5`) on the full unfrozen 40M trunk (`value_path`), regardless of buffer correlation.
- **Cause C (Rank 4):** Unconditioned target mixture (`h0/h1/m0/m1` + 3 arms) vs. clean `mirror` self-play.

### Minimal 3-Arm Short Diagnostic (~45–60 GPU minutes total, **zero code edits**!)

Run **three 6,000-step arms** (`~15–20` min each at `~1,200` win/s; recall `m13-critic` had already spiked to `val_bce = 0.4898`, `AUC = 0.8660`, `bank = 0.7400 / 0.2643` by step 6,000, and peaked on contested at step 2,000!), evaluating every `1,000` steps (`--eval-every 1000 --warmup 500 --steps 6000`) on the **exact same `val_600` and `run-holdout-seg4-fv`**:

1. **Arm 1 — Decorrelate the buffer ONLY (keeps `lr=5e-5` and `trainable=value_path`):**
   - Cut windows-per-game `5×` (`--keep 0.02`, giving `~9` win/game instead of `45`, ~`1,800` games/buffer at `--shuffle-buffer 16384`, cutting same-game overlap ~`20×` to `~0.14` win/game/batch and `~4` prior windows spread over `~1,000+` global steps):
   ```bash
   uv run python -m anvil.training.finetune_value \
     --ckpt data/training/big-run/iter-405/train/last.pt --full-vis --trainable value_path \
     --store-glob 'data/trajectories/m13-control-i*' 'data/trajectories/m13-control2-i*' 'data/trajectories/m13-nosearch-i*' \
     --keep 0.02 --shuffle-buffer 16384 --lr 5e-5 --warmup 500 --steps 6000 --eval-every 1000 --workers 12 \
     --bank data/runs/run-holdout-seg4-fv --out data/training/m13-critic-diag-decorr
   ```
   *(Memory check: `16,384` buffered windows/worker across 12 workers ≈ `~10–14 GB` host RAM; if RAM is tight, use `--workers 8 --shuffle-buffer 16384` or `--workers 12 --shuffle-buffer 12288`.)*
2. **Arm 2 — Lower LR ONLY (keeps `keep=0.10` and `buffer=4096`):**
   - Drop `--lr` 5× to `1e-5` (still 3.3× `big-run`'s trunk LR, right where `m13-critic` began recovering at step 28k!):
   ```bash
   uv run python -m anvil.training.finetune_value \
     --ckpt data/training/big-run/iter-405/train/last.pt --full-vis --trainable value_path \
     --store-glob 'data/trajectories/m13-control-i*' 'data/trajectories/m13-control2-i*' 'data/trajectories/m13-nosearch-i*' \
     --keep 0.10 --shuffle-buffer 4096 --lr 1e-5 --warmup 500 --steps 6000 --eval-every 1000 --workers 12 \
     --bank data/runs/run-holdout-seg4-fv --out data/training/m13-critic-diag-lr1e5
   ```
3. **Arm 3 — Combined Fix (decorrelated buffer + conservative LR `1e-5`, plus optional mirror-only follow-up if needed):**
   ```bash
   uv run python -m anvil.training.finetune_value \
     --ckpt data/training/big-run/iter-405/train/last.pt --full-vis --trainable value_path \
     --store-glob 'data/trajectories/m13-control-i*' 'data/trajectories/m13-control2-i*' 'data/trajectories/m13-nosearch-i*' \
     --keep 0.02 --shuffle-buffer 16384 --lr 1e-5 --warmup 500 --steps 6000 --eval-every 1000 --workers 12 \
     --bank data/runs/run-holdout-seg4-fv --out data/training/m13-critic-diag-both
   ```
   *(Optional 15-min Arm 3b if you also want to test Cause C directly: same flags as Arm 3, replacing `--store-glob` with mirror-only stores `'data/trajectories/m13-*-i[0-9][0-9][0-9]-*'` and checking mirror-only contested Spearman via `scripts/critic_read.py`.)*

### What Each Outcome Means

| Outcome at steps 2k–6k (vs. baseline `val_bce 0.4025`, `bank 0.778 / 0.321`, and `m13-critic` @ 6k `0.4898`, `0.740 / 0.264`) | Interpretation | Next Action |
|---|---|---|
| **Arm 1 (`keep=0.02, buf=16384, lr=5e-5`) stays near/below `0.40` while train loss stays `~0.38–0.41`** | **Cause A (in-buffer game correlation)** was overwhelmingly the driver; `lr=5e-5` is even viable once batches are decorrelated. | Launch full run with low `keep` (ideally `1–2` windows/game per pass via small-code `max_per_game` or `keep=0.01–0.02`) + large buffer; sweep `lr ∈ {1e-5, 3e-5}`. |
| **Arm 1 still degrades (`val_bce > 0.44`, bank `< 0.75`), while Arm 2 (`lr=1e-5`) and Arm 3 stay `< 0.40` and lift contested `≥ 0.38`** | **Cause B (LR `5e-5` too hot for unfrozen 40M trunk on 0/1 outcomes)** dominates even on decorrelated batches. | Keep trunk LR `≤ 5e-6–1e-5` (or freeze bottom trunk layers / unfreeze top `2–4` layers + `cards` + `value_head`, matching `rank-critic-c2v3` and our module-swap result where `cards` alone gained `+0.026` contested!). |
| **Arm 1 partially improves (`~0.42–0.44`), Arm 2 partially improves (`~0.41–0.43`), and ONLY Arm 3 clears `< 0.39` val BCE and `≥ 0.39` contested** | **Both Cause A and Cause B are active** (our primary prediction given the `d4-critic-fullvis` precedent, the `0.4%` ADR-0118 trunk sensitivity, and the `-0.20` buffer trough). | Run full critic with **both** fixes (low windows/game + large buffer + `lr ≤ 1e-5` or differential trunk/head LR + mild dropout `0.05–0.1` on critic tower). |
| **Even Arm 3 improves `val_bce` (`< 0.39`) on `val_600` but fails to lift `bank contested` past `0.37` (or hurts `h0/h1` vs `mirror`)** | **Cause C (target mixture / binary outcome ceiling)** is now binding: `0/1` terminal outcomes on the mixed corpus cannot beat `0.39` contested without mirror-only filtering or rollout-truth targets (ADR-0125 layer 1). | Run Arm 3b (mirror-only); if mirror-only still caps below bar 1 (`+0.07` contested), binary outcomes alone are insufficient and the track routes to scoping / rollout stream. |

*(Also worth waiting 15 minutes to see `m13-critic`'s own step 36k–40k finish! At step 34k it has already climbed back to `val_bce 0.4234`, `bank 0.7801 / 0.3653`, and if it crosses `val_bce < 0.4025` at steps 38k–40k, that alone gives a free confirmation before launching the 3-arm diagnostic.)*

---

## 5. Would Different Data Help? (184 Precons / ~17,000 Unique-Pairing Games vs. Sampling Changes)

**No—switching to a 17,000-game, 1-game-per-pairing precon dataset would almost certainly make this critic run *worse*, not better, for five concrete reasons** `[ran + read + judgment]`:

1. **It attacks the wrong failure mode (`[ran]`):** Our Turn-`≤ 3` diagnostic and module-swap test directly refuted deck-pairing memorization as the cause of `m13-critic`'s collapse (`partial_corr(p, train_pair_wr | deck_diff)` *fell* from `0.1246` to `0.0452`, Turn-`≤ 3` held-out val *improved* `0.571 → 0.556` BCE / `0.759 → 0.780` AUC, and `cards` alone improved bank contested `+0.026`). The actual memorization is **within-game in-buffer memorization of ~45–60 windows per game**, which depends on `windows_per_game / buffer_size` and `lr`, **not** on whether deck pairings repeat across games. A 17k-game dataset with the same `keep=0.10, buffer=4096, lr=5e-5` will fail in the **exact same way** on step 2,000 of Epoch 1!
2. **8.6× fewer games = 8.6× worse multi-epoch overfitting `[ran + judgment]`:** `C(184, 2) = 16,836` games is **8.6× smaller** than the `146,403` won games already on disk (`140,304` train). At `keep=0.10`, 16,836 games is only `~700K` windows/epoch; running `40,000` steps (`10M` windows) would recycle every single game's single binary outcome **~14 epochs (~600 gradient updates per game)**, causing catastrophic *persistent* game memorization on top of in-buffer memorization!
3. **1 game per pairing does *not* eliminate deck-strength memorization `[read]`:** In [ADR-0130 Addendum 3](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0130-m13-held-out-precon-read.md#L107-L119), the 178/184 Commander precons have massive individual deck-strength spread—winrates from **`0.151` to `0.893`** (`SD = 0.140`, Elo spread `112`). With one game per unordered pairing, every deck still plays **183 games**, so the model can still trivially predict Turn-0 winrate from individual commander strength (just as `iter-405` already gets `corr(p, deck_diff) = 0.904` on the 113-deck pool).
4. **Severe card-pool and policy-distribution mismatch `[read]`:** Per [ADR-0130](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0130-m13-held-out-precon-read.md#L19-L28), **80.3% of non-basic cards (5,939 of 6,525) and 179 of 184 commanders in the 184 precons are outside `iter-405`'s 1,701-card `cf2ca6ba` pool** (mapping to blank `-1` rows unless the card/ability tables are extended), `iter-405` plays at a `-9.2pp` deficit on them, and `m13-critic`'s purpose (ADR-0125 layer 2, bars 1 & 3) is to judge `iter-405`'s Duel Commander states (`run-holdout-seg4-fv`) and supply unbiased GAE baselines on `iter-405`'s 113-deck self-play trajectories. Training the critic on precon games moves it off-distribution for both bars and requires tens of box-hours to generate 17,000 new games.
5. **What *actually* helps on the existing 146,403 games (zero game generation!) `[ran + judgment]`:**
   - **Fix the sampling first:** Sample **1–4 windows per game per pass** (either `--keep 0.005–0.02` with `--shuffle-buffer 16384–32768`, or a tiny 10-line change to `StoreSetWindows` that draws `k=2`–`4` random windows per game per epoch and/or merges across workers—wait: `140,304` games × `4` windows/game = `561K` well-decorrelated windows/epoch where **every batch of 256 draws from ~250 distinct games** and a game never sits in the buffer for 20+ consecutive steps!). Notice `--keep 0.01` already exists with zero code changes (`~4.4` windows/game → `~930` games per 4,096 buffer, `~3,700` games per 16,384 buffer), though at `keep=0.01` CPU decoding throughput drops ~2× since 10× more zstd frames are decompressed per kept window (a small one-time pre-extracted window shard or `k=4` per game keeps GPU utilization high).
   - **Fix the optimization on the existing data:** Lower trunk LR to **`3e-6`–`1e-5`** (or differential LR: trunk `5e-6`, `cards` + `value_head` `3e-5`–`5e-5`, or freeze bottom 6 trunk layers as in `rank-critic-c2v3`), add light regularization (e.g., `dropout=0.1` in a critic-only copy or L2-SP / weight-decay toward `iter-405` weights so the trunk cannot drift 16% off its board-reading manifold), and compute a running-mean train loss + out-of-buffer train probe for honest diagnostics.
   - **Clean the target mixture (secondary, after sampling+LR):** If bar 1/3 still lags after fixing buffer-chasing + trunk LR, restrict to **mirror-only** (`73,102` won games, `~50%` WR, zero opponent-identity confounding) or condition on opponent type / downweight `mirror` by `0.5` so mirror games don't carry 2× window weight over `h0/h1`.
   - *(Where diverse precon data **would** help later: only once the project actually opens Era-1 precon pool growth—ADR-0130—with an extended card table, to improve out-of-pool card generalization, not to fix `m13-critic`'s current validation degradation.)*

---

## What I Could Not Check

- **Full `val_600` (all `50,572` windows) on CPU for `iter-405`, `best.pt`, and `last.pt`:** Under the 4-thread CPU limit, scoring all `50,572` windows × 3 checkpoints would take ~35–45 minutes; instead I scored `VAL_80` (`1,215` windows), three 30-game slices (`val_600[0:30]`, `[200:230]`, `[570:600]`, `7,289` windows), and a length-weighted 150-game sample across all of `val_600` (`val_600[::4]`, `2,410` windows), plus all `1,894` rows of `run-holdout-seg4` / `run-holdout-seg4-fv`.
- **Checkpoints from the trough (`steps 8k–20k`) and latest recovery (`steps 30k–34k`):** `finetune_value.py` overwrites `last.pt` at every eval and keeps only `best.pt` (step 2k), so intermediate trough checkpoints (`step 8k–14k`) no longer exist on disk, and my frozen scratch copy of `last.pt` is from **step 26,000** (`val_bce 0.4882`), before the live run reached step 34,000 (`val_bce 0.4234`, `bank 0.7801 / 0.3653`).
- **Live GPU training/experiments (Arms 1–3 above):** No GPU or training launches were permitted (hard limits), so the exact quantitative split between pure buffer decorrelation (`keep=0.02, buf=16384`) and pure LR reduction (`lr=1e-5`) awaits the 45-minute 3-arm diagnostic.
- **Gradient norms / AdamW second-moment statistics during `m13-critic`:** `finetune_value.py` does not log `grad_norm` or optimizer state (`last.pt` saves only `model` and `config`), so clipping frequency at `--clip 1.0` could not be measured from the logs.
- **Downstream bar 3 (`grad_probe_cross`) and bar 4 (Ante `corr(raw, ledger)`):** Not run on `best.pt` or `last.pt` (separate branch / outside scope and CPU/memory budget).
