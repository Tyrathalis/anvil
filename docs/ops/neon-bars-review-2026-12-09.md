# Neon review, 2026-12-09 (10:18): the second critic's bars 3 and 4, before the scoping session

**Doc status:** record · an independent review by Gemini 4 Neon (through `agy`, with command access under the user's go-ahead of 12-09 for this review; read-only, 8 GB and 4 threads, no GPU), with the launching session's check of its findings on top. Neon's report follows unedited below the rule. Its scripts are not kept in the repository.

## What was checked here

Neon ran from 09:32 to 10:18 (46 minutes, by the launch and exit times). `git status` was clean of anything of Neon's afterwards, in the main checkout and in the `grad-probe` worktree.

| # | Neon's finding | Checked here |
|---|---|---|
| 1 | Every figure of bars 3 and 4 in the record recomputes from the saved outputs, but for one: the mean absolute gap between the critic's and the served head's values is 0.071, not 0.067 | Confirmed from the two value dumps: 0.0712 on 405,502 windows. The record's 0.067 was the 60-trajectory smoke's figure, quoted as if it were the full set's |
| 2 | Bar 3, term 1: paired by bucket, S at λ = 0.9 over S at 0.97 is 2.6 ± 1.4, with a 7% bootstrap chance of meeting 1.5. The growth itself is firm: S(0.9) − S(0.97) is +3.4 standard errors and S(0.8) − S(0.9) is +6.8 | Not recomputed. It agrees with this session's note that the ratio is loose and the curve is not |
| 3 | Bar 3, term 3 could not pass at this size: a critic with no bias at all would expect about 1.1 standard errors on 1,440 trajectories, and 2.5 needs about 7,500 | Not recomputed; the arithmetic follows from the table's own standard errors. This session said the term "has little power" and still counted it as a failed term. It should be read as not informative |
| 4 | All of the growing signal is in the cast-against-pass choice at priority; the other 17 policy heads read zero at every λ | Not recomputed. `grad_probe_report.py`'s `heads` group is everything outside the trunk, the assembler and card encoder included, which hid this |
| 5 | The critic's mean gradient and the served head's are nearly one vector at each λ (noise-corrected cosine 0.98 to 0.99), and the three-figure agreement of S at 0.97 is chance inside a paired standard error of 50% | Not recomputed. It withdraws this session's "Surprised" reading that the agreement points to something the two share beyond their games |
| 6 | The two nets fail for different reasons. Subtracting the mean of value minus outcome in each (phase, active player) cell removes the critic's apparent gain from casting over passing (+0.0112, t 5.4, to +0.0005) and flattens its pass-bias gradient across λ; the served head's survives the same subtraction. The critic's cell offsets are steeper: own first main +0.024 against own combat +0.005 | The cell offsets are this session's own table and match. The subtraction result is Neon's, on CPU, on 60 trajectories for the gradient and on two-option windows of all 1,440 for the cast-against-pass gap, with shifts fitted on the same games. Not recomputed. This session did not run the shift on the critic; it carried the served head's result over |
| 7 | The critic is the better predictor on the on-policy windows: cross-entropy 0.4048 against 0.4241, paired −0.0193 ± 0.0079 | Cross-entropies confirmed from the dumps (0.40480 and 0.42408); the paired error is Neon's. The record's "no closer to the outcome by phase" is true of the cell means and wrong as a statement of accuracy |
| 8 | Bar 4's 953 games are four samplings of 240 seeds, so `certify`'s intervals are about 1.45 times too narrow and its split-half β mixes samplings of one seed | Confirmed in the manifests: the twelve stores share one seed base and three pairings files. This session wrote "953 games" as if independent. Clustered by seed, Neon reads the critic against the served head at +0.0125 ± 0.0139 and the served head against the old critic at −0.0475 ± 0.0184 |
| 9 | The critic beats the served head on draws (correlation with the outcome 0.193 against 0.173) and loses on openers (0.096 against 0.159); play-or-draw alone gives a ratio of 0.988, so the old critic adds almost nothing | Not recomputed |
| 10 | The record's explanation of the positive draw-node mean is impossible: if the card drawn is uniform over the pool, the mean is zero for any value function. It is a small fault in the ledger's node extraction, present in 55 of 62 earlier Ante reports, largest on `reveal` nodes and turn 1 | The logic is right and this session's explanation is withdrawn. The 62-report count and the per-method breakdown are not recomputed. The root cause is not found |
| 11 | Recommendation, in order: housekeeping (withdraw the promotion, name `iter-405` the Ante evaluator or park Ante); one 20-minute probe of the critic with out-of-fold cell shifts; a lookahead-distillation pilot of 16 to 18 hours as the main bet; layer 3 low and conditional | Judgment, for the scoping session. Nothing is run or decided here |

---

# Independent Review: `m13-critic-2` Bars 1–4 Before the Scoping Session

## Verdict

Every headline number in [m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L949-L1011) and [ADR-0125-value-head-track.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0125-value-head-track.md#L125-L129) recomputes to machine precision from the saved probe and ledger files (with one minor typo: mean $|V_c - V_s|$ is `0.0712`, not `0.067`) **[ran]**, and the operational calls—keep raw `m13-critic-2` values out of RL advantages and do not use `m13-critic-2` to save Ante—hold **[judgment]**. However, **two of the session's central interpretations are wrong or incomplete** **[ran][judgment]**. First, on Bar 3, the session stopped short of running its own `--grad-probe-vshift-file` check on `m13-critic-2`: direct propensity-weighted causal-impulse ablations on CPU show that `m13-critic-2` actually **removed most of `iter-405`'s non-phase board bias**, only to fail Bar 3 because its opponent-blind training mixture (`50%` self / `40%` heuristic / `10%` MC) created a **`2.5×` steeper `(phase, is_ap)` sawtooth** (`own MAIN1` `+0.0243` vs `own COMBAT_BEGIN` `+0.0053`); subtracting `(phase, is_ap)` cell means wipes out `m13-critic-2`'s `k=1` phantom `cast - pass` jump (`+0.01121` $\to$ `+0.00045`, `t=+5.36` $\to$ `+0.20`) and flattens its `pass_head.2.bias` gradient across $\lambda \in [0.80, 0.97]$ (`+2.99e-5` $\to$ `+2.90e-5`), whereas `iter-405`'s jump survives—making a 20-minute GPU probe with out-of-fold phase shifts the single cheapest decisive test left before closing offline critics **[ran][judgment]**. Second, on Bar 4, the `953` Ante games are **4 CRN salts of only `240` unique seeds** (`41.3%` exact draw overlap), so `certify.py` underestimates every SE by `~1.45×` and leaks salts across its split-half $\hat\beta$; once seed-clustered, `critic2` and `iter-405` are indistinguishable (`Δvr_cv = +0.0125 ± 0.0139`, `z=+0.90`), `critic2` actually edges `iter-405` on draws (`r=0.193` vs `0.173`) and loses only on openers (`r=0.096` vs `0.159`), and the pooled draw-node positive mean—whose record explanation is mathematically impossible—is a **real, recurring small fault in `anvil/ante/ledger.py`** (`55/62` historical Ante runs positive, $p < 10^{-10}$; `t = +6.46` on `124,297` independent-seed mirror draws) that cancels in symmetric game sums (`t = -0.31`, `-0.01`) **[ran]**. For the scoping session, I recommend: (1) immediate housekeeping (withdraw `avg-169-173`, keep `iter-405` if Ante is run at all, prune the `67 GB` `.sums`), (2) the 20-minute out-of-fold `vshift` Bar 3 check (stop if full-trunk $S$ still grows or non-priority heads stay zero), (3) rank ADR-0125 Layer 3 low/conditional (only if reopening lookahead), and (4) put primary box budget behind a **KL-anchored lookahead-distillation pilot (~16–18h)** to test whether single-pass `v1` can absorb the proven `+2.32 ± 0.55pp` lookahead headroom, branching to the `v2` representation boundary and Era-1 pool growth if not **[judgment]**.

---

## 1. Are the Figures Right?

### What I Recomputed
1. **Bar 3 (`m13-critic-bar3`):** Recomputed `S`, `S_se`, `sigma2`, `sigma2_se`, and all `35` `(λ, group)` entries directly from `probe.pt` bucket Gram matrices (`data/runs/m13-critic-bar3/lam*/probe.pt`) and compared to [report.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-bar3/report.json); streamed 20 pairs of 5 GB `probe.pt.sums` files (mmap, 1–2 at a time) to recompute every cross-Gram in [cross.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-bar3/cross.md), [cross-served.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-bar3/cross-served.md), plus critic-vs-served and critic-vs-debias same-$\lambda$ crosses **[ran]**.
2. **Bar 4 Ante (`m13-critic-ante`):** Recomputed raw/corrected winrates, split-half $\hat\beta$, `corr_raw_lsum`, `var_ratio`, `var_ratio_cv`, `90%` intervals, `ledger_mean`, and class node/game means directly from `all.ledger.jsonl` (`953` games, `1,874` opener nodes, `14,102` draw nodes) and `self.ledger.jsonl` (`477` games) for `critic2`, `iter405`, and `oldcritic`, and checked against [all.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-ante/critic2/all.json), [iter405/all.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-ante/iter405/all.json), and [oldcritic/all.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-ante/oldcritic/all.json) **[ran]**.
3. **Phase table & value dumps:** Recomputed every cell of [dump/table.txt](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-ante/dump/table.txt) and [m13-gae-debias/table.txt](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-gae-debias/table.txt) directly from `values.jsonl` (`1,440` trajectories, `405,502` windows) with 240-seed clustered SEs **[ran]**.
4. **Bars 1–2 (`m13-critic-2`):** Verified against `data/training/m13-critic-2/{metrics.jsonl,critic-read.jsonl,temperature.jsonl,run.log}` and audited [critic_temperature.py](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/critic_temperature.py) **[read]**.

### Exactness Audit

| Output | Basis | Reported | Recomputed | Status |
|---|---|---|---|---|
| Bar 3 `report.json` (`35` triples) | `40` buckets, `1,440` trajs, `240` games | see table below | `max \|diff\| = 1.735e-18` | Exact **[ran]** |
| Bar 3 `cross.md` / `cross-served.md` | streamed `.sums`, `40` buckets | `t = +1.8` / `+2.0` at $\lambda=0.9$ | `+1.76` / `+1.96` (`+1.149e-5 ± 6.53e-6` / `+1.418e-5 ± 7.24e-6`) | Exact **[ran]** |
| Bar 3 metadata parity | `bar3`, `gae-probe`, `gae-cross`, `gae-debias` | `0` skips, `0` tripwire | `kl_mu = 1.5e-5`, `rho_clip = 0.65036`, identical bucket `n_traj` | Exact **[ran]** |
| Record L990 mean `\|V_c - V_s\|` | `405,502` windows (`values.jsonl`) | `0.067` | **`0.07123`** (`RMS = 0.10589`, `r = 0.9530`) | **Minor error** (`+0.0042`) **[ran]** |
| Ante `all` (`critic2`/`iter405`/`old`) | `953` games (`all.ledger.jsonl`) | `vr_cv = 0.950 / 0.937 / 0.985` | `0.9496 / 0.9371 / 0.9846` (all `all.json` fields match to 4–6 digits) | Exact **[ran]** |
| Ante `self` (`critic2`/`iter405`/`old`) | `477` games (`self.ledger.jsonl`) | `vr_cv = 0.940 / 0.935 / 0.986` | `0.9400 / 0.9353 / 0.9858` (all fields match) | Exact **[ran]** |
| Phase table (`dump/table.txt`) | `405,502` windows, `1,440` trajs | overall `+0.016` vs `+0.011`; `3:1` `+0.024` vs `+0.014` | `+0.01593 ± 0.00865` vs `+0.01140 ± 0.00820`; `3:1` `+0.0243 ± 0.0116` vs `+0.0139 ± 0.0105` (240-seed SE) | Exact **[ran]** |

#### Recomputed Bar 3 Trunk Table (`40` buckets, `1,440` trajs, `240` games, jackknife SEs) **[ran]**

| $\lambda$ | Critic $S \pm \mathrm{SE}$ ($t$) | Critic $\sigma^2 \pm \mathrm{SE}$ | Served $S \pm \mathrm{SE}$ ($t$) | Served $\sigma^2 \pm \mathrm{SE}$ | Paired $\Delta S_{c-s} \pm \mathrm{SE}$ ($t$) | $\sigma^2_c / \sigma^2_s \pm \mathrm{SE}$ |
|---|---|---|---|---|---|---|
| `1.00` | `+3.222e-6 ± 1.38e-5` (`+0.23`) | `6.614e-2 ± 6.71e-3` | `+8.272e-6 ± 1.93e-5` (`+0.43`) | `7.064e-2 ± 8.56e-3` | `-5.05e-6 ± 8.79e-6` (`-0.57`) | `0.9363 ± 0.0355` |
| `0.97` | `+4.495e-6 ± 2.78e-6` (`+1.62`) | `8.370e-3 ± 7.08e-4` | `+4.494e-6 ± 2.98e-6` (`+1.51`) | `8.591e-3 ± 6.82e-4` | `+7.80e-10 ± 2.24e-6` (`+0.00`) | `0.9743 ± 0.0291` |
| `0.95` | `+6.184e-6 ± 2.36e-6` (`+2.62`) | `5.230e-3 ± 4.11e-4` | `+6.349e-6 ± 2.59e-6` (`+2.45`) | `5.496e-3 ± 3.99e-4` | `-1.64e-7 ± 2.10e-6` (`-0.08`) | `0.9515 ± 0.0289` |
| `0.90` | `+1.171e-5 ± 2.52e-6` (`+4.65`) | `2.961e-3 ± 2.11e-4` | `+1.324e-5 ± 3.11e-6` (`+4.25`) | `3.338e-3 ± 2.26e-4` | `-1.53e-6 ± 2.35e-6` (`-0.65`) | `0.8871 ± 0.0309` |
| `0.80` | `+2.123e-5 ± 3.26e-6` (`+6.51`) | `1.958e-3 ± 1.30e-4` | `+2.661e-5 ± 4.33e-6` (`+6.15`) | `2.403e-3 ± 1.53e-4` | `-5.38e-6 ± 3.02e-6` (`-1.78`) | `0.8148 ± 0.0351` |

#### Recomputed Phase Table Top Cells (`405,502` windows, `240`-seed clustered SEs) **[ran]**

| Cell (`ph:is_ap`) | $n$ windows | Critic $V-R \pm \mathrm{SE}$ | Served $V-R \pm \mathrm{SE}$ | Paired $\Delta(V_c - V_s) \pm \mathrm{SE}$ ($t$) |
|---|---:|---|---|---|
| **All windows** | `405,502` | `+0.01593 ± 0.00865` | `+0.01140 ± 0.00820` | `+0.00452 ± 0.00348` (`+1.30`) |
| `3:1` (own `MAIN1`) | `75,994` | `+0.0243 ± 0.0116` | `+0.0139 ± 0.0105` | `+0.0104 ± 0.0046` (`+2.24`) |
| `3:0` (opp `MAIN1`) | `40,742` | `+0.0205 ± 0.0109` | `+0.0171 ± 0.0079` | `+0.0034 ± 0.0055` (`+0.63`) |
| `10:1` (own `MAIN2`) | `26,006` | `+0.0178 ± 0.0123` | `+0.0081 ± 0.0101` | `+0.0097 ± 0.0049` (`+1.97`) |
| `5:1` (own `COMBAT_BEGIN`) | `25,557` | `+0.0053 ± 0.0074` | `+0.0063 ± 0.0075` | `-0.0010 ± 0.0030` (`-0.33`) |
| `10:0` (opp `MAIN2`) | `24,722` | `+0.0364 ± 0.0196` | `+0.0277 ± 0.0164` | `+0.0086 ± 0.0059` (`+1.45`) |
| `11:1` (own `END_OF_TURN`) | `19,246` | `+0.0064 ± 0.0078` | `+0.0072 ± 0.0082` | `-0.0008 ± 0.0033` (`-0.24`) |
| `11:0` (opp `END_OF_TURN`) | `18,243` | `+0.0093 ± 0.0074` | `+0.0118 ± 0.0079` | `-0.0025 ± 0.0031` (`-0.81`) |
| `5:0` (opp `COMBAT_BEGIN`) | `17,671` | `+0.0162 ± 0.0074` | `+0.0073 ± 0.0078` | `+0.0088 ± 0.0029` (`+3.02`) |

Also worth noting on accuracy (not reported in the record): on these exact `405,502` on-policy windows, `m13-critic-2` **significantly improves Window BCE** (`0.40480 ± 0.01731` vs `iter-405`'s `0.42408 ± 0.01833`; paired $\Delta = -0.01928 \pm 0.00794$, `t = -2.43`, 240-seed SE; Brier `0.13263` vs `0.14015`) despite having a slightly higher overall `V - R` offset (`+0.0159` vs `+0.0114`, `t = +1.30`, not resolved) **[ran]**. And in Bar 2's [critic_temperature.py](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/critic_temperature.py), the reference `iter-405` (`T = 1.1264 ± 0.0421`) was evaluated on `full_vis=True` validation windows rather than masked windows (fair as a starting-point check, not a masked served-head calibration read) **[read]**.

---

## 2. Is Bar 3's Verdict Supported, and How Strongly?

**Short answer:** **Yes on the qualitative verdict** (under raw `m13-critic-2` values, trunk $S(\lambda)$ unmistakably grows as $\lambda$ falls), **weakly on the literal Term 1 ratio alone**, and **no on Term 3**, because Term 3 is structurally impossible for an unbiased low-signal critic to pass at `N = 1,440` **[ran][judgment]**.

### Term 1: `S(0.9) / S(0.97) <= 1.5` (Fail — weak on the single ratio, decisive on the full curve)
Because the `40` buckets share the exact same `1,440` trajectories (`240` games) across all $\lambda$, the ratio must be evaluated paired by bucket **[ran]**:

| Statistic (trunk, `40` shared buckets) | Critic (`m13-critic-bar3`) | Served (`m13-gae-probe`) | Basis |
|---|---|---|---|
| Paired jackknife `S(0.9) / S(0.97)` | **`2.605 ± 1.396`** | `2.946 ± 1.560` | 40-bucket jackknife **[ran]** |
| Log-ratio 95% CI | **`[0.95, 7.15]`** | `[1.05, 8.26]` | delta-method on $\log(S_{0.9}/S_{0.97})$ **[ran]** |
| Paired bootstrap median (`CI90` / `CI95`) | **`2.71`** (`[1.41, 11.02]` / `[1.29, 19.65]`) | `3.02` (`[1.55, 13.41]` / `[1.41, 23.60]`) | `B = 10,000` bucket bootstrap (`S97 > 0` in `97.0%` / `95.6%`) **[ran]** |
| `P(S(0.9) <= 1.5 * S(0.97))` | **`0.0709`** | `0.0386` | `B = 10,000` paired bootstrap **[ran]** |
| `P(S(0.9) <= S(0.97))` | **`0.0014`** | `0.0005` | `B = 10,000` paired bootstrap **[ran]** |
| Linear threshold `S(0.9) - 1.5*S(0.97)` | **`+4.969e-6 ± 3.08e-6` (`t = +1.61`)** | `+6.499e-6 ± 3.27e-6` (`t = +1.99`) | 40-bucket jackknife **[ran]** |
| Flatness test `S(0.9) - S(0.97)` | **`+7.216e-6 ± 2.14e-6` (`t = +3.37`)** | `+8.746e-6 ± 2.44e-6` (`t = +3.59`) | 40-bucket jackknife **[ran]** |
| Step `S(0.9) - S(0.95)` | **`+5.527e-6 ± 1.32e-6` (`t = +4.20`, ratio `1.89 ± 0.45`)** | `+6.891e-6 ± 1.50e-6` (`t = +4.59`, ratio `2.09 ± 0.48`) | 40-bucket jackknife **[ran]** |
| Step `S(0.8) - S(0.9)` | **`+9.517e-6 ± 1.40e-6` (`t = +6.81`)** | `+1.337e-5 ± 1.66e-6` (`t = +8.08`) | 40-bucket jackknife **[ran]** |
| Span `S(0.8) - S(0.97)` | **`+1.673e-5 ± 3.23e-6` (`t = +5.19`, ratio `4.72 ± 2.90`)** | `+2.211e-5 ± 3.76e-6` (`t = +5.88`, ratio `5.92 ± 3.53`) | 40-bucket jackknife **[ran]** |

- **What `1,440` trajectories can and cannot resolve on Term 1:** Because `S(0.97) = +4.495e-6 ± 2.78e-6` is only `+1.62σ` above zero, the ratio `S(0.9) / S(0.97)` has a heavy right tail (`±1.40` jackknife SE), and the well-behaved linear threshold test `S(0.9) - 1.5*S(0.97)` is only **`t = +1.61`** (about `7.1%` bootstrap probability of actually meeting `<= 1.5`) **[ran]**. So on the literal two-point ratio alone, Term 1 fails only modestly. **Across the full curve, however, growth as $\lambda$ falls is rock-solid**: `S(0.9) > S(0.97)` at **`+3.37σ`**, `S(0.9) > S(0.95)` at **`+4.20σ`**, and `S(0.8) > S(0.9)` at **`+6.81σ`** **[ran]**. This also holds cleanly in both trunk weight matrices (`31.47M` params: `S(0.9)/S(0.97) = 2.23 ± 1.20`, `S(0.8) = +7.68e-6`, `+6.40σ`) and LayerNorm/biases (`51.2K` params carrying `63.7%` of trunk `S(0.9)`: `2.88 ± 1.58`, `S(0.9)-1.5*S(0.97)` `t = +1.96`) **[ran]**.

### Term 2: `sigma2(1.0) / sigma2(0.9) >= 10` (Decisive Pass)
- Paired 40-bucket jackknife: **`22.34 ± 2.03`** (95% CI `[18.36, 26.31]`) against critic's own $\lambda=1$ (`6.614e-2`), and **`23.85 ± 2.78`** against served head's $\lambda=1$ (`7.064e-2`; served own ratio `21.16 ± 2.50`) **[ran]**. Note, however, that at $\lambda=1$ itself `m13-critic-2` only reduces trunk variance by **`6.4% ± 3.6%`** (`0.9363 ± 0.0355`) over `iter-405`—confirming Neon's 12-07 CPU ceiling that state-value baselines move $\lambda=1$ PG variance very little **[ran][read]**.

### Term 3: `cross(μ(0.9), μ(1.0)) / SE >= 2.5` (Mis-sized — Structurally Contradicts Term 1 at `N = 1,440`)
- Recomputed cross-bucket inner products (`40` buckets, leave-bucket-out) **[ran]**:
  - `c10 · c90 = +1.149e-5 ± 6.53e-6` (**`t = +1.76`**, `cos = +1.87`, `noise_r = 0.389`).
  - `s10 · c90 = +1.418e-5 ± 7.24e-6` (**`t = +1.96`**, `cos = +1.44`, `noise_r = 0.344`).
- **Why Term 3 cannot be trusted as evidence against the critic:** The cross-check measures $\hat\mu_{1.0} \cdot \hat\mu_{0.9} = \|\hat\mu_{0.9}\| \, (\hat\mu_{1.0} \cdot \hat u_{0.9})$. Its noise floor along unit direction $\hat u_{0.9}$ is $\mathrm{SE}(\hat\mu_{1.0} \cdot \hat u_{0.9}) \approx 6.53\times 10^{-6} / \sqrt{1.171\times 10^{-5}} = 1.91\times 10^{-3}$ (`2.12e-3` for `s10`) **[ran]**. To clear `2.5σ`, the true $\lambda=1$ gradient's projection $\mu_{\text{true}} \cdot \hat u_{0.9}$ must exceed **`4.77e-3`** (corresponding to $S_{\text{true}} \ge 2.28\times 10^{-5}$)—which is **larger than $\|\hat\mu(0.9)\| = 3.42\times 10^{-3}$ itself** and **`2.25×` larger than $\|\hat\mu(0.97)\| = 2.12\times 10^{-3}$** **[ran][judgment]**.
- **Consequence:** A **perfect, zero-bias oracle critic** whose $S(\lambda)$ stayed flat at the apparent true scale $S_{\text{true}} \approx 4.5\times 10^{-6}$ ($\|\mu_{\text{true}}\| \approx 2.12\times 10^{-3}$) would expect a Term 3 $t$-statistic of only **`~1.1σ`** at `N = 1,440` (and would need **`N ≈ 7,500` trajectories** to expect `2.5σ`) **[ran][judgment]**. In other words, Term 3 could only pass at `N = 1,440` if `S_true` were `~5×` bigger than `S(0.97)` or if `c10` got a lucky positive noise draw—failing Term 3 at `+1.76σ / +1.96σ` is an artifact of bar sizing, not an independent failure of `m13-critic-2` **[judgment]**.

---

## 3. What Explains the Shape of Bar 3?

### First, What the Shape Actually Is (`[ran]`)
Streamed `.sums` cross-Grams and parameter-group decompositions pin down four hard facts:
1. **`μ_critic(λ)` and `μ_served(λ)` are nearly the exact same 1-D vector across $\lambda \in [0.80, 0.97]$:**
   - Within critic: `cos(c97, c95) = +1.008`, `cos(c97, c90) = +1.033`, `cos(c95, c90) = +1.010`, `cos(c90, c80) = +1.004` (noise-corrected cosines $> 1$ reflect unbiased denominator noise) **[ran]**.
   - Critic vs served (same $\lambda$): `cos(c95, s95) = +0.981` ($\|\Delta\mu\|^2 = +2.37\times 10^{-7} \pm 2.83\times 10^{-7}$, `t = +0.84`, `noise_r = 0.838`); `cos(c90, s90) = +0.989` (`t = +1.45`, `noise_r = 0.791`); `cos(c80, s80) = +0.992` (`t = +2.35`, `noise_r = 0.752`); critic vs served-debiased `cos(c80, d80) = +0.990` **[ran]**.
2. **100% of the growing low-$\lambda$ signal lives in priority `cast-vs-pass` (`[prio_choice]`), and 0% in the other 17 policy heads:**
   - Critic `[prio_choice]`: `S` rises from `+4.04e-7 (+1.43σ)` at $\lambda=0.97$ to `+1.01e-6 (+3.70σ)` at `0.90` and `+1.84e-6 (+5.45σ)` at `0.80`; scalar `pass_head.2.bias` tracks $\sqrt{S_{\text{trunk}}}$ in fixed proportion (`+0.0255, +0.0246, +0.0234, +0.0230` across `0.97..0.80`, nearly identical to served's `+0.0226..+0.0220`) **[ran]**.
   - Critic `[non_prio_heads]` (all 17 `atk`, `blk`, `tgt`, `x`, `bool`, `num` heads combined): `S = +1.54e-8 (+0.53σ)` at `0.97`, `+1.68e-9 (+0.24σ)` at `0.90`, `+2.48e-9 (+0.59σ)` at `0.80`—**dead flat at zero** **[ran]**.
3. **Why `S(0.97)` agreed to three figures (`4.495e-6` vs `4.494e-6`):** Nothing mysterious forces three-digit equality: the paired difference is `+7.80e-10 ± 2.24e-6` (`t = +0.00`) **[ran]**. Exact third-digit match is coincidence inside a `±50%` paired SE, sitting on top of `~87%` shared trajectory noise (`corr(A_c, A_s) = 0.8745` at $\lambda=0.97$ across all `405,502` windows; `noise_r = 0.838` at `0.95`) and near-collinear mean vectors (`cos ≈ 0.98`) **[ran]**.

### Plausible Explanations, Ranked and Tested

#### Explanation A (PROVEN PRIMARY DRIVER — MISSED BY THE SESSION): `m13-critic-2`'s `2.5×` steeper `(phase, is_ap)` sawtooth from opponent-blind mixture training
- **Mechanism:** Casting a spell or playing a land in `own MAIN1` keeps the next window in the same `(phase, is_ap)` cell (`ΔP(stay same phase:ap at t+1) = +0.7166 ± 0.0463, t = +15.49` on all `1,440` trajectories' `2-opt` windows), whereas passing transitions out of `MAIN1` (`3:1`) into `COMBAT_BEGIN` (`5:1`) or the opponent's turn **[ran]**. Under `m13-critic-2`, the `(phase, is_ap)` error drop from `3:1` (`+0.0243`) to `5:1` (`+0.0053`) is **`+1.90pp`**—**`2.5×` steeper** than `iter-405`'s `+0.76pp` (`+0.0139` to `+0.0063`) **[ran]**. Why? `m13-critic-2` trained on an opponent-blind mixture (`50%` mirror @ `50%` + `40%` heuristic @ `~61.4%` + `10%` MC @ `~50.9%` $\implies$ prior `~53.1%`, `+3.1pp` above self-play; searched + search-off) **[read][judgment]**. On the probe's self-play stores (`269,132` windows), `mean(V_c) = 0.5107` vs `mean(R) = 0.4926` (`+1.81pp`), concentrated in neutral main-phase cells (`3:1`, `10:1`, `10:0`), whereas `5:1` (`COMBAT_BEGIN`, already conditioned on having an attack, higher `mean_R`) has only `+0.53pp` (`+0.75pp` in self-play) **[ran]**. Passing from `3:1` to `5:1` therefore produces a phantom `TD` drop `V(t+1) - V(t) ≈ -1.9pp`, which low-$\lambda$ GAE rewards as a positive `cast - pass` advantage!
- **Direct separation test I ran (`[ran]`):** Because the session assumed from `m13-gae-debias` (on `iter-405`, where phase shifts removed only `23–31%` of `S`) that phase shifts would not explain `m13-critic-2`, it **never ran `--grad-probe-vshift-file` on `m13-critic-2`** **[read]**. I tested it directly on CPU using:
  1. **Full multi-opt (`n_cand >= 2`, exact `bf16` `p_pass`) on `60` trajectories (`40` unique seeds, `11,673` priority windows, propensity weight `w = 240.8`)**—reproducing the full probe's `pass_head.2.bias` surge (`critic2` `+4.20e-5` at `0.97` $\to$ `+9.61e-5 (+2.9σ)` at `0.80`; full probe `+5.41e-5` $\to$ `+1.06e-4`) **[ran]**.
  2. **All `1,440` trajectories' exact `2-opt` windows (`51,937` windows, `w = 316.7`)** **[ran]**.

  Subtracting the `(phase, is_ap)` cell table (`dump/cells.json` for `critic2`, `m13-gae-debias/vshift.json` for `iter405`) produces a **stark divergence between the two nets** **[ran]**:

  | Unconfounded Propensity-Weighted `ATE(cast - pass)` | Raw `critic2` ($t$) | **Debiased `critic2`** ($t$) | Raw `iter-405` ($t$) | **Debiased `iter-405`** ($t$) | Basis |
  |---|---|---|---|---|---|
  | Multi-opt `ALL`, `k=1` | `+0.01121 ± 0.00209` (`+5.36`) | **`+0.00045` (`+0.20`)** | `+0.01064 ± 0.00244` (`+4.36`) | **`+0.00695` (`+2.76`)** | `60` trajs, `40`-seed SE **[ran]** |
  | Multi-opt `ALL`, `k=2` | `+0.00849 ± 0.00219` (`+3.89`) | **`-0.00138` (`-0.67`)** | `+0.00777 ± 0.00348` (`+2.23`) | `+0.00415` (`+1.20`) | `60` trajs, `40`-seed SE **[ran]** |
  | Multi-opt `ALL`, `k=3` | `+0.00941 ± 0.00252` (`+3.73`) | **`+0.00225` (`+0.91`)** | `+0.00996 ± 0.00239` (`+4.17`) | **`+0.00584` (`+2.49`)** | `60` trajs, `40`-seed SE **[ran]** |
  | Multi-opt `own_MAIN1_noland`, `k=1` | `+0.01651 ± 0.00296` (`+5.57`) | **`+0.00104` (`+0.36`)** | `+0.01545 ± 0.00442` (`+3.49`) | **`+0.00948` (`+2.17`)** | `60` trajs, `40`-seed SE **[ran]** |
  | Multi-opt `own_MAIN1_land`, `k=1` | `+0.01247 ± 0.00337` (`+3.70`) | **`-0.00234` (`-0.69`)** | `+0.01386 ± 0.00448` (`+3.09`) | `+0.00815` (`+1.84`) | `60` trajs, `40`-seed SE **[ran]** |
  | All-1440 `2-opt` `ALL`, `k=1` | `+0.00738 ± 0.00251` (`+2.94`) | **`-0.00023` (`-0.09`)** | `+0.01093 ± 0.00322` (`+3.39`) | **`+0.00815` (`+2.53`)** | `1,440` trajs, `240`-seed SE **[ran]** |
  | Exact `pass_head.2.bias` (`0.97` $\to$ `0.95` $\to$ `0.90` $\to$ `0.80`) | `+4.20` $\to$ `+4.65` $\to$ `+6.44` $\to$ `+9.61` (`×1e-5`, `+2.9σ`) | **`+2.99` $\to$ `+2.83` $\to$ `+2.88` $\to$ `+2.90`** (`×1e-5`, `+0.9σ`, **flat!**) | `-0.17` $\to$ `+0.12` $\to$ `+2.16` $\to$ `+5.98` (`×1e-5`, `+2.4σ`) | `-0.31` $\to$ `-0.31` $\to$ `+0.95` $\to$ `+3.44` (`×1e-5`, `+1.4σ`, still grows) | `60` trajs, `11,673` windows **[ran]** |

  **Crucial implication:** `m13-critic-2` and `iter-405` gave nearly the same Bar 3 curve for **different underlying mixtures of causes**—`iter-405` had ~25% phase sawtooth and ~75% non-phase cast-valuation error, while `m13-critic-2` largely fixed the non-phase error in `own MAIN1`/`MAIN2` and replaced it with a `2.5×` larger `(phase, is_ap)` sawtooth **[ran][judgment]**.
- **What separates this cleanly on the full trunk:** Re-running `m13-critic-bar3` on GPU (~20 min) with **out-of-fold** `(phase, is_ap)` shifts (fit on odd games, applied to even, or fit on validation self-play windows) via `--grad-probe-vshift-file` **[judgment]**.

#### Explanation B (CONFIRMED RESIDUAL): Non-phase `stack_nonempty` valuation jump & no TD consistency
- Even after subtracting `(phase, is_ap)` cell means, `stack_nonempty` retains a `k=1` jump under `m13-critic-2` (`+0.01476 ± 0.00742, t=+1.99` multi-opt; `+0.01221 ± 0.00590, t=+2.07` on all-1,440 `2-opt`), because casting onto a non-empty stack stays in the same `(phase, is_ap)` cell (`debiased-c` identical to raw `critic2` at `k=1`) **[ran]**. More generally, Monte Carlo outcome regression (`BCE(V(s_t), R)`) never constrains `E[V(s_{t+1}) - V(s_t) | s_t, a_t]`, and `m13-critic-2` moved its trunk weights only `3.19%` (`value_head 2.42%`) from `iter-405` **[ran]**.
- **What separates it:** If out-of-fold `(phase, is_ap)` debiasing on GPU leaves full-trunk `S(0.8) / S(0.97) > 1.5` (or leaves `stack_nonempty` carrying a surge), non-phase TD inconsistency is still fatal **[judgment]**.

#### Explanation C (UNRESOLVED / SMALL): Genuine real cast-more signal at high $\lambda$
- On the 60-traj multi-opt sample, `opp_turn` shows a positive `pass_head.2.bias` gradient (`+7.80e-5, t=+2.7` at $\lambda=0.97$) that **shrinks** as $\lambda$ falls (`+3.11e-5` at `0.90`, `+1.45e-5` at `0.80`), and on all-1,440 `2-opt` windows `opp_turn` has positive outcome `ATE(k=inf) = +0.0562 ± 0.0324 (+1.73σ)` **[ran]**. A true `λ`-independent policy-gradient component of size `S ≈ 2–4e-6` is compatible with the data, but `[non_prio_heads]` staying at `0` (`t = +0.24..+0.59`) shows that even at `22×` lower noise, GAE is not yet surfacing non-priority decision signal **[ran][judgment]**.
- **What separates it:** Out-of-fold phase-debiased full-trunk probe across $\lambda \in \{0.97, 0.95, 0.90, 0.80\}$ (and checking whether `S` stays flat AND `[non_prio_heads]` rises) **[judgment]**.

#### Explanations Ruled Out by Checks (`[ran]`)
1. **Fault in `--critic-ckpt` loading, `rl.py` window building, or task coverage:** Ruled out. Audited [rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/grad-probe/anvil/training/rl.py) (`--critic-ckpt` & `--grad-probe*`) and [grad_probe.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/grad-probe/anvil/training/grad_probe.py) **[read]**. Verified `m13-critic-2/best.pt` has exact `263/263` `state_dict` key parity with `iter-405`, `sched_proj == 0`, genuine weight drift (`cards 4.93%`, `trunk 3.19%`, `value_head 2.42%`, `assemble 0.16%`), `mean |V_c - V_s| = 0.0712`, and `-0.0193 ± 0.0079` (`t = -2.43`) better Window BCE on the probed trajectories **[ran]**. Task coverage between trainer (`PriorityWindows`) and probe (`rl.py`) matches on `403,964 / 405,502` (`99.62%`) of windows (only `1,538` mandatory `trigger` windows = `0.38%` are absent from `PriorityWindows`) **[ran]**.
2. **`1/T` trajectory-length weighting (`rl.py:2350`):** Ruled out. Replacing `1/T` with constant `1/T_bar` in the exact `pass_head.2.bias` calculation leaves the low-$\lambda$ surge unchanged or slightly steeper on both the 60-traj multi-opt sample (`critic2` `0.97 -> 0.80`: `invT +4.20e-5 -> +9.61e-5 (+2.9σ)` vs `constT +6.64e-5 -> +1.03e-4 (+2.8σ)`) and all-1,440 `2-opt` windows (`invT` and `constT` track within `10%`), and `ATE(cast - pass)` on `1/T` is unresolved (`+1.25e-4 ± 2.05e-4, t=+0.61` on 2-opt; `-3.36e-4 ± 2.3e-4, t=-1.46` on 60-traj multi-opt) **[ran]**.
3. **Non-decisive draws (`r=0` for both seats):** Ruled out. Only `3/480` self-play games (`7/960` total) are non-decisive; dropping them shifts `2-opt` `pass_head.2.bias` by `< 7%` (`+1.94e-6` $\to$ `+1.79e-6`) **[ran]**.

---

## 4. Is the Ante Reading Supported?

### Core Methodological Flaw Missed by the Session: 4× CRN Salt Duplication
The `953` decisive games (`477` self-play) are **not 953 independent games**: they are **4 CRN salts (`crn-s1`..`s4`) of only `240` unique seeds** (`120` in `self`; games-per-seed distribution `{4: 235, 3: 3, 2: 2}`) sharing deck pairings, opening hands, and shuffled libraries (`41.3%` of exact `(g, p, turn, card)` draws in `s1` recur identically in `s2`) **[ran]**. Moreover, [certify.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/ante/certify.py#L80-L98) splits `half = np.arange(n) % 2` (leaking correlated salts across the two split halves used to fit $\hat\beta$) and bootstraps `corrected_cv` at fixed $\hat\beta$ rather than refitting inside each resample **[read]**. Together, this causes `certify.py` to **underestimate single-checkpoint and paired SEs by `~1.4×–1.5×`** **[ran]**.

### Paired Variance-Ratio Differences (`B = 5,000` paired bootstrap) **[ran]**

Negative $\Delta$ means the first checkpoint has lower variance (better).

| Comparison | Subset | Point $\Delta\mathrm{vr}$ | Game-boot fixed-$\beta$ (SE, `z`, `CI90`) | **Seed-cluster refit-$\beta$ (SE, `z`, `CI90` / `CI95`)** |
|---|---|---:|---|---|
| `critic2 − iter405` (`β=1`) | All (`953` / `240` seeds) | `+0.0233` | `±0.0139` (`+1.68`, `[+0.0006, +0.0459]`) | **`±0.0205` (`+1.14`, `[-0.0101, +0.0564]` / `[-0.0159, +0.0644]`)** |
| `critic2 − iter405` (`cv`) | All (`953` / `240` seeds) | `+0.0125` | `±0.0091` (`+1.37`, `[-0.0026, +0.0274]`) | **`±0.0139` (`+0.90`, `[-0.0086, +0.0374]` / `[-0.0130, +0.0415]`)** |
| `critic2 − oldcritic` (`β=1`) | All (`953` / `240` seeds) | `-0.0499` | `±0.0215` (`-2.32`, `[-0.0848, -0.0138]`) | **`±0.0328` (`-1.52`, `[-0.1041, +0.0039]` / `[-0.1129, +0.0149]`)** |
| `critic2 − oldcritic` (`cv`) | All (`953` / `240` seeds) | `-0.0350` | `±0.0118` (`-2.96`, `[-0.0548, -0.0156]`) | **`±0.0188` (`-1.86`, `[-0.0646, -0.0032]` / `[-0.0723, +0.0023]`)** |
| `iter405 − oldcritic` (`β=1`) | All (`953` / `240` seeds) | `-0.0731` | `±0.0189` (`-3.87`, `[-0.1035, -0.0418]`) | **`±0.0275` (`-2.66`, `[-0.1178, -0.0275]` / `[-0.1275, -0.0188]`)** |
| `iter405 − oldcritic` (`cv`) | All (`953` / `240` seeds) | `-0.0475` | `±0.0122` (`-3.90`, `[-0.0672, -0.0274]`) | **`±0.0184` (`-2.59`, `[-0.0780, -0.0171]` / `[-0.0850, -0.0127]`)** |
| `critic2 − iter405` (`cv`) | Self (`477` / `120` seeds) | `+0.0047` | `±0.0121` (`+0.38`, `[-0.0153, +0.0248]`) | **`±0.0179` (`+0.26`, `[-0.0182, +0.0412]` / `[-0.0237, +0.0470]`)** |
| `critic2 − oldcritic` (`cv`) | Self (`477` / `120` seeds) | `-0.0458` | `±0.0179` (`-2.57`, `[-0.0752, -0.0167]`) | **`±0.0287` (`-1.60`, `[-0.0908, +0.0022]` / `[-0.1012, +0.0126]`)** |
| `iter405 − oldcritic` (`cv`) | Self (`477` / `120` seeds) | `-0.0505` | `±0.0176` (`-2.87`, `[-0.0794, -0.0222]`) | **`±0.0270` (`-1.87`, `[-0.0989, -0.0116]` / `[-0.1105, -0.0043]`)** |

*(Single-checkpoint seed-clustered refit-$\beta$ `90%` CIs on All `953`: `critic2` `0.9496 [0.9144, 0.9821]`, `iter405` `0.9371 [0.8989, 0.9712]`, `oldcritic` `0.9846 [0.9610, 0.9995]` **[ran]**.)*

### Nuances Behind the Ante Headline
1. **Is the verdict supported?** **Largely yes, with tighter caveats:** `critic2` is statistically indistinguishable from `iter-405` (and numerically slightly worse: `+0.0125 ± 0.0139`, `z = +0.90`; self-play `+0.0047 ± 0.0179`, `z = +0.26`), so there is zero case for replacing `iter-405` with `critic2` as an Ante evaluator **[ran][judgment]**. `iter-405` cleanly beats `oldcritic` even after seed clustering (`-0.0475 ± 0.0184`, `z = -2.59`), while `critic2` over `oldcritic` is clear at `90%` (`[-0.0646, -0.0032]`, `z = -1.86` refit-$\beta$; `-2.03` fixed-$\beta$) and marginal at `95%` (`[-0.0723, +0.0023]`) **[ran]**.
2. **Component breakdown missed by the record (`[ran]`):**
   - **`die` alone** (`on_play` winrate `0.5593`) yields `vr = 0.9883` (`r = +0.1085`, `1 - r^2 = 0.9882`) with **no critic at all**. Thus `oldcritic` (`vr_cv = 0.9846`, `vr_luck(β=1) = 1.0301`, `r_luck = +0.0895`) adds virtually **nothing (`~0.37%`)** over `die` alone!
   - **Between `critic2` and `iter-405`, the loss is entirely on `opener`, NOT `draw`:** `critic2` actually **outperforms `iter-405` on `draw`** (`r = +0.1926` vs `+0.1731` all; `+0.1831` vs `+0.1559` self) and loses only on **`opener`** (`r = +0.0961` vs `+0.1590` all; `+0.1479` vs `+0.1914` self) **[ran]**. Likely cause: `m13-critic-2` at `keep = 0.02` saw almost no `mulliganKeepHand` windows (`~0.04` per game) and was noisy on full-vis turn-0 hands, whereas `iter-405` kept its `big-run` opener calibration **[judgment]**. Either way, `1.053×` (`critic2`) and `1.067×` (`iter-405`) are nowhere near ADR-0119's `1.5×` (`vr <= 0.667`) target **[read][ran]**.

### Assessing the Pooled Draw-Node Positive Mean (`+0.00095`, `t=3.37` critic2; `+0.00101`, `t=3.99` iter405)
1. **The record's explanation is mathematically false.** [m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1008) says *"A net that values the card drawn a little above the average card it could have drawn would read so."* That is impossible: for *any* value function $v$ (however biased), if `actual ~ Uniform(pool)` independently of the evaluation record `dec` and `v(actual)` uses the identical forward path as counterfactuals, then $\mathbb{E}[v(\text{actual}) - \mathbb{E}_{c \in \text{pool}}[v(c)]] \equiv 0$ identically. I verified the surgery path is exact (`0` extra hand keys beyond `{e, n, z, c}`; CPU `bf16` identity check `max |v_act - v_swap_act| = 0.000e+00` across `25` draw nodes) **[ran]**.
2. **CRN clustering deflates today's `t`-stats substantially:** Clustering over the `240` unique seeds lowers `critic2` from `t = +3.37` to **`+2.32`** (`+0.000949 ± 0.000409`) and `iter-405` from `t = +3.99` to **`+2.56`** (`+0.001010 ± 0.000394`), while `oldcritic` is `+0.000077 ± 0.000301` (`t = +0.26`); and `critic2` and `iter-405` are `r = 0.817` correlated on the same nodes (not two independent tests) **[ran]**.
3. **Nonetheless, it IS a real, systematic fault in `anvil/ante/ledger.py`, not finite-seed noise.** Proof across the historical archive **[ran]**:
   - Across **all `62` historical Ante JSON reports** (`data/runs/ante-*.json`, `971,618` draw nodes), **`55 / 62` (`88.7%`, two-sided sign test $p < 10^{-10}$)** have a positive pooled draw-node mean (node-weighted mean `+0.000235`).
   - On the **exact same `12,793` independent-seed mirror games** (`124,297` draw nodes), weak `d2-sa` ([ante-cert-20260712-v11.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/ante-cert-20260712-v11.json), `vr_cv = 0.9936`) read `-0.000032` (`t = -0.33`), whereas stronger `d4-critic-fullvis` ([ante-cert-20260713-fullvis.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/ante-cert-20260713-fullvis.json), `vr_cv = 0.9516`) read **`+0.000505 ± 0.000078`** (game-clustered **`t = +6.46`**; unsigned per-game sum `+0.004908 ± 0.000760`, `t = +6.46`, ruling out ratio-of-sums pooling).
   - Because the positive mean scales with how well the critic distinguishes good cards from bad cards, the underlying fault is a **small violation of conditional uniformity of `actual` over `pool` given `node.dec` and inclusion in `nodes`** **[ran][judgment]**.
   - **What I isolated vs what remains open:** In `cert-0713`, clear non-uniform/state-conditioned method leaks jump out (`m = reveal`: `+0.00517, t = +20.66, n = 4,658`; `turn == 1`: `+0.01820, t = +19.97, n = 635`; `m = chooseOptionalCosts`: `-0.00282, t = -7.25, n = 5,699`; `m = playTrigger`: `-0.01461, t = -12.01, n = 97`), **and** a real residual persists even on `turn >= 2 & m == chooseSpellAbilityToPlay` (`+0.000503 ± 0.000085, t = +5.93, n = 106,221`, concentrated at `turns_remaining >= 4`: `+0.000532, t = +5.36`, ruling out end-of-game censoring) **[ran]**. In today's `crn-s1..s4` (`14,102` nodes), `p_shuf_in_gap` is negligible (`n = 1`), cross-fitted card-identity uniformity is near zero (`+0.000175 ± 0.000166, t = +1.06` card-only; `-0.000066 ± 0.000079, t = -0.84` deck×card), and basic-land draw rate matches pool expectation (`-0.00050 ± 0.00274`, `t = -0.18`), yet `clean_t2+` (`n = 13,913`) still carries `+0.00099` (`critic2`) / `+0.00107` (`iter405`)—with method anomalies (`prev_m = confirmReplacementEffect +0.01249, t=+3.04`; `payCostToPreventEffect +0.00909, t=+2.95`; `chooseCounterType -0.00542, t=-3.26`), unpoisoned `chooseSingleCardForZoneChange` (`Brainstorm`), and an intriguing split between kept openers (`mull1=True`: `c2 +0.00144, t_seed=+3.26`; `i405 +0.00173, t_seed=+4.29`) vs mulliganed openers (`mull1=False`: `-0.00069, -0.74` / `-0.00138, -1.38`; though within-game kept-minus-mulled on `G=78` seeds is noisy at `-0.00002 ± 0.00212`) **[ran]**.
   - **Severity:** **Minor for symmetric reads, real as a certification fault.** Because both seats experience the same positive bias, it cancels in the signed game-level ledger (`seat0_sum` `t = -0.31` critic2, `t = -0.01` iter405; `ledger_t = -0.85, -0.95`) **[ran]**. It does **not** overturn Bar 4's variance-ratio ranking, but it **does** violate Ante's zero-mean certification invariant and can introduce `~0.0005 × Δn_draws` bias in asymmetric matchups where one policy/deck draws more cards or hits different skip/method rates **[judgment]**.

---

## 5. What Do the Four Bars Together Say About This Critic?

### What `m13-critic-2` Is Good For vs Not Good For
- **Good for (high confidence) `[ran][read][judgment]`:**
  - **Mid-game full-visibility state ranking and probability calibration:** `+0.1046 ± 0.0237` (`4.4σ`) contested Spearman on `run-holdout-seg4-fv` (`0.4255` vs `0.3209`), `+0.0374 ± 0.0073` holdout Spearman (`0.8158` vs `0.7784`), calibrated global temperature `T = 1.0239 ± 0.0399`, and **`-0.01928 ± 0.00794` (`t = -2.43`) lower Window BCE** on the `405,502` on-policy probe windows.
  - **Offline diagnostics / state-difficulty scoring** (e.g., ranking full-vis game trajectories or identifying contested states).
- **Not good for (high confidence) `[ran][judgment]`:**
  - **Raw (undebiased) GAE bootstrapping in RL:** Its opponent-blind training mixture produces a `+1.90pp` `MAIN1 -> COMBAT_BEGIN` phase sawtooth that drives the exact same `cast-more` bias surge as `iter-405`, while surfacing zero signal across all 17 non-priority heads and cutting $\lambda=1$ trunk variance by only `6.4% ± 3.6%`.
  - **Ante variance reduction:** `1.053×` effective sample multiplier (`vr_cv = 0.950`) against ADR-0119's `1.5×` target; worse opener calibration than `iter-405` (`r = 0.096` vs `0.159`), and no better overall (`+0.0125 ± 0.0139`).
- **Uncertain / conditional (moderate confidence) `[ran][judgment]`:**
  - **Phase-debiased or self-play-only GAE bootstrapping:** Still open pending one 20-minute GPU test (`--grad-probe-vshift-file`, out-of-fold) because our CPU causal-impulse ablation showed `m13-critic-2` fixed most of `iter-405`'s non-phase main-phase cast error.
  - **Layer 3 masked-student distillation:** Open by Bar 1, but **less attractive than Bar 1 makes it look**: `m13-critic-2`'s own masked contested Spearman peaked at step 3,000 (`0.374`) and **fell to `0.356`** by step 15,000 (vs `iter-405` `0.321`, unpaired `±0.038`), showing most of the `+0.105` gain leans on opponent-hand visibility that a masked student cannot read **[read][judgment]**.

### Did the Four Bars Measure What They Were Meant To?
Not cleanly—each bar had a blind spot that explains why Bars 1–2 passed easily while Bars 3–4 disappointed **[judgment]**:
- **Bar 1 (`run-holdout-seg4-fv`):** Only contains quiescent, **empty-stack `MAIN1` windows** (`500` games) **[read]**. It is structurally blind to phase transitions (`MAIN1 -> COMBAT`), non-empty stack states (where `m13-critic-2` still has a `+1.48pp` jump), and mulligan openers (where `m13-critic-2` underperformed `iter-405`), and it is now **over-read across 6 runs** (effectively a dev set) **[ran][read]**.
- **Bar 2 (validation loss, AUC, global `T`):** Measured global scalar calibration (`T = 1.024`) on the **mixed-opponent validation set**, so it was blind to the `+1.81pp` self-play mean offset and the `+1.90pp` per-phase sawtooth; and `critic_temperature.py` evaluated the reference `iter-405` on `full_vis=True` rather than masked windows **[read][ran]**.
- **Bar 3 (`m13-critic-bar3`):** Measured the right failure mode qualitatively (growth of $S(\lambda)$ as $\lambda$ falls), but paired an unstable denominator (`S(0.97)` at `+1.62σ`) with a **Term 3 (`2.5σ`) that even a zero-bias oracle fails at `N = 1,440`** (`~1.1σ` expected), and never included an out-of-fold phase-debiased control alongside the raw read **[ran][judgment]**.
- **Bar 4 (`m13-critic-ante`):** Ran on 4×-duplicated CRN seeds (`240` unique seeds masquerading as `953` games), mixed self-play and heuristic matchups, didn't report paired CIs or the critic-free `die` floor (`0.988`), and missed a real draw-node extraction fault **[ran]**.

---

## 6. What Should the Scoping Session Weigh? (Ordered Recommendation)

Weighing [m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L184-L219) ("Proposal for the next scoping" + the 12-09 critic block) and [ADR-0125](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0125-value-head-track.md#L62-L69) Layer 3, here is the ordered agenda I recommend **[judgment]**:

### Priority 1: Zero-Risk Housekeeping & Clean State (`~15 min`, no box time)
- **Withdraw the `m13-nosearch/avg-169-173` promotion** back to `big-run/iter-405` (already proposed in [m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L186)) **[read][judgment]**.
- **Ante evaluator of record:** Do **not** switch to `m13-critic-2`; either declare `big-run/iter-405` (masked served head, free, `vr_cv = 0.937`) the evaluator of record over `d4-critic-fullvis` (`0.985`, barely above `die`-only `0.988`) or park Ante until a better variance-reduction route exists. Do not merge `grad-probe` until [grad_probe_report.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/grad-probe/scripts/grad_probe_report.py#L59-L60) splits actual policy heads from `assemble` + `cards` **[ran][judgment]**.
- **Storage hygiene:** Archive the small `probe.pt` / cross-Gram outputs and delete the `~67 GB` of `probe.pt.sums` once Priority 2 finishes **[read][judgment]**.
- **Defer `value_pretrain.value_logits` stack-row fix** to the next explicit recipe boundary (matches the session's call) **[read][judgment]**.

### Priority 2: One Cheap Decisive Critic Check Before Closing Offline GAE (`~20 min` GPU, `0` Java)
- **Run `m13-critic-bar3` with out-of-fold `(phase, is_ap)` `--grad-probe-vshift-file`** (fit cell shifts on half the games / validation self-play windows, apply to the rest) across $\lambda \in \{0.97, 0.95, 0.90, 0.80\}$ **[judgment]**.
- **Why:** Our CPU ablation proved that `(phase, is_ap)` debiasing wipes out `m13-critic-2`'s `k=1` phantom cast jump (`+5.36σ` $\to$ `+0.20σ`) and flattens `pass_head.2.bias` (`+2.99e-5` $\to$ `+2.90e-5`), unlike `iter-405` **[ran]**. Spending 20 GPU minutes to check full-trunk $S(\lambda)$ and `[non_prio_heads]` resolves the open question of [m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L199-L209) cleanly **[judgment]**.
- **Stop rule:** If out-of-fold phase-debiased `m13-critic-2` still shows `S(0.8) > 1.5 * S(0.97)` (or `S(0.9) - S(0.97)` $> 2\sigma$) OR `[non_prio_heads]` stays indistinguishable from zero, **close outcome-trained offline critics for GAE permanently**. Only if trunk $S(\lambda)$ actually flattens *and* `[non_prio_heads]` rises does a ~45-min **self-play-only** (or opponent-conditioned) critic retrain merit consideration **[judgment]**.

### Priority 3 (Primary Box Bet for Network-Alone Strength): KL-Anchored Lookahead Distillation Pilot (`~16–18h` box time)
- **What:** Regenerate `iter-405 + lookahead` games with observations saved and run a KL-anchored Expert-Iteration / imitation-distillation pilot on `iter-405` (replacing the stalled search-off pure-PG route as the primary signal test) **[read][judgment]**.
- **Why:** Pure RL from `iter-405` has hit a near-zero signal-to-noise wall (consecutive 25-iteration trunk cosines `~+0.003` from iter 350 to 500; `λ=1` PG variance cannot be reduced more than `1.4–1.6×` by any state baseline) **[read][ran]**. By contrast, `iter-405 + lookahead` is the **only proven, measured strength headroom** on this pin (`+2.32 ± 0.55pp` over network-alone, without needing new Java fork machinery) **[read][judgment]**. Testing whether single-pass `v1` can absorb it answers two critical questions at once: (a) whether there is still policy headroom inside the `v1` architecture, and (b) whether we should proceed directly to the **`v2` representation boundary + Era-1 precon pool growth** **[judgment]**.
- **Stop rule:** Read the distilled checkpoint network-alone head-to-head against `iter-405` on `5,000` fresh-seed games (`SE ≈ 0.55pp`). If it gains `< +1.1pp` (`< 2σ`), **declare the `v1` single-pass ceiling reached** on this pool and pivot cleanly to the **`v2` boundary + Era-1 pool growth** (with the clean staircase / fresh retrain noted in [m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L298)) **[judgment]**.

### Priority 4 (Ranked Low / Strictly Conditional): ADR-0125 Layer 3 (Distilling Masked Served Head from `m13-critic-2`)
- **Cost:** Cheap to train (`~1h` GPU offline regression onto `m13-critic-2` targets on existing stores, `stop-grad` on trunk), plus **`~4–5h` box time** for a 5,000-game paired with-lookahead read (and another `~4–5h` for a rolls 2 $\to$ 4 re-read if the first passes) **[read][judgment]**.
- **Why ranked low:**
  1. By construction (`stop-grad` trunk), Layer 3 **cannot move network-alone strength** (`0.0pp`), and earlier value-head improvements priced a better leaf at `< 1pp` with lookahead (`+0.82 ± 1.20pp` recovery transplant; rolls-4 `-1.23 ± 0.83pp`) **[read]**.
  2. `m13-critic-2`'s own masked contested Spearman fell after step 3,000 (`0.374` $\to$ `0.356` vs `0.321` for `iter-405`), suggesting only `~+0.03–0.05` masked contested ceiling from this teacher **[read][judgment]**.
  3. Even a better masked served head cuts $\lambda=1$ PG variance by `< 10%` (`m13-critic-2` itself with full visibility only cut $\lambda=1$ trunk $\sigma^2$ by `6.4% ± 3.6%`) **[ran]**.
- **When to run / stop rule:** Only schedule Layer 3 if the user explicitly prioritizes **reopening lookahead search** over network-alone strength. If run, gate strictly: (a) offline student must beat `iter-405` by `>= +0.04` masked contested Spearman on a *fresh* (non-`run-holdout-seg4`) rollout slice before touching box hours; (b) if it clears that, stop unless the 5,000-game with-lookahead read beats `iter-405 + lookahead` by `>= +1.1pp` (`>= 2σ`) **[judgment]**.

### What I Would NOT Do
1. **Do NOT launch an 84-hour (or 65-iteration) RL arm with raw `m13-critic-2` GAE advantages**, and do not run another un-debiased critic sweep hoping a higher Bar 1 Spearman fixes Bar 3 **[ran][judgment]**.
2. **Do NOT build ADR-0125 Layer 1 (online generation-fork truth stream, ~25–30% search-off overhead + Java/determinism surface)** before proving that either a better leaf moves lookahead by `> 1pp` or a debiased critic actually surfaces multi-head RL gradient signal **[read][judgment]**.
3. **Do NOT invest further box hours in `m13-fbpair` / pivotal-decision forks** until there is a validated cheap finder and combat/stack/multi-turn coverage; M7 (`ADR-0052`/`ADR-0053`) and `m13-fbpair` already show single unguided priority forks are low-yield and expensive **[read][judgment]**.
4. **Do NOT chase ADR-0119's `1.5×` Ante bar with outcome-trained critics.** At `1.053×–1.067×` (`r ≈ 0.22–0.25`), the gap to `1.5×` (`r ≈ 0.58`) is a factor of `~6×` in explained variance (`r²` `0.05–0.06` vs `0.33`), not a small tuning delta **[ran][judgment]**.

---

## 7. Anything Else Missed or Over-Read

1. **The `4×` CRN seed duplication in `m13-critic-ante` and `certify.py`'s split-half leakage (`[ran][read]`):** Treating `4` CRN salts of `240` seeds as `953` i.i.d. games deflated all reported Ante interval widths by `~1.45×` and let correlated salts land in both halves of `half = np.arange(n) % 2` in [certify.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/ante/certify.py#L80-L85). Any future Ante certification on CRN stores must cluster by `game_index`/seed for both split-half $\hat\beta$ and bootstrapping.
2. **Phase-debiasing `m13-critic-2` was never tried (`[read][ran]`):** The session extrapolated from `iter-405` (`m13-gae-debias`, `23–31%` reduction) to `m13-critic-2` without checking, missing that `m13-critic-2`'s `2.5×` steeper `MAIN1 -> COMBAT` sawtooth explains essentially 100% of its `k=1..3` phantom cast jump on CPU.
3. **`grad_probe_report.py` still defines `heads = all - trunk` (`[read]`):** Lines [59–60](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/grad-probe/scripts/grad_probe_report.py#L59-L60) bundle `assemble` (`29.8M` params) and `cards` (`0.7M` params) into `heads`, hiding the critical fact that `[non_prio_heads]` (`17` heads) have `S ≈ 0` (`t = +0.24..+0.59`) while `[prio_choice]` carries the entire head signal (`+5.45σ` at $\lambda=0.8$) **[ran]**.
4. **Over-reading `m13-critic-2`'s phase table as "no closer to the outcome" (`[read][ran]`):** [m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L1009) notes `+0.016` vs `+0.011` (`Δ = +0.0045 ± 0.0035, t = +1.30`, not even resolved) and concludes *"The critic is no closer to the outcome by phase."* In fact, `m13-critic-2` **beats `iter-405` on Window BCE (`-0.0193 ± 0.0079, t = -2.43`)** on those exact windows; its defect is specifically a **per-phase mean shift** from the mixed-opponent training prior, not worse per-window accuracy **[ran]**.
5. **`oldcritic` (`d4-critic-fullvis`) adds almost zero value to Ante beyond the free coin-flip (`die`) term (`[ran]`):** `die` alone gets `vr = 0.9883` (`1 - r^2 = 0.9882`) vs `oldcritic`'s `0.9846` (`vr_luck(β=1) = 1.0301`). Keeping `d4-critic-fullvis` listed as Ante evaluator of record is misleading.
6. **Bank & seed-set exhaustion (`[read]`):** `run-holdout-seg4` / `-fv` has now been read across **6 runs**, and the `11-07` eval seed set across **11 checkpoint reads** against one draw of `iter-405` ([m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L205-L217)). Any fresh claim (especially Layer 3 or a distillation pilot) needs a fresh holdout/seed draw.
7. **Historical Ante draw-node fault (`55/62` positive, `cert-0713` `t = +6.46`) (`[ran]`):** Not a one-off from `m13-critic-ante`, and not caused by value bias; `extract()` in [ledger.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/ante/ledger.py#L229-L291) fails pooled zero-mean on both `reveal`/`turn=1`/`chooseOptionalCosts` methods and `clean_t2+` draws whenever the evaluator is sharp enough to notice.

---

## What I Could Not Check

1. **GPU rerun of `m13-critic-bar3` with out-of-fold `--grad-probe-vshift-file`:** Hard limits forbade GPU execution and launching `anvil.runs`. My phase-debiasing proof on `m13-critic-2` therefore rests on exact CPU `bf16` multi-opt `pass_head.2.bias` + causal-impulse runs on `60` trajectories (`11,673` windows) corroborated by all `1,440` trajectories' `2-opt` windows (`51,937` windows), rather than the full `67.9M`-parameter trunk across all `1,440` trajectories.
2. **Self-play-only (or opponent-conditioned) critic retrain:** Cannot test whether training `m13-critic-2` solely on self-play (or with an opponent-type token) removes the `+1.90pp` `MAIN1 -> COMBAT` sawtooth without launching training.
3. **Fresh-seed Ante store:** All 12 stores of `m13-critic-ante` share `240` CRN seeds; I could not generate independent-seed games to measure Ante variance ratios with tighter true SEs.
4. **Root cause of the `clean_t2+` historical Ante draw-node residual:** I proved the pooled draw-node positive mean is a real recurring ledger fault (`55/62` historical runs; `cert-0713` `turn>=2 & chooseSpellAbilityToPlay` `t = +5.93`) and ruled out surgery asymmetry, shuffle-in-gap, end-of-game censoring (`rem = 0..3` are zero), basic-land rate skew, and card-identity-only skew in `crn-s1..s4`. Pinpointing whether the remaining `+0.0005`–`+0.0010` on `clean_t2+` comes from subtle post-draw state conditioning (`S(X)` interacting with $X$ when Forge auto-passes or fires intermediate abilities), unlogged/skipped library-manipulation effects (`draw_lib_delta` / unpoisoned cantrips), or Forge's deck/hand randomization (`FilteredHands` / mulligan interaction) requires stepping through Forge game logs or a controlled pre-draw-vs-post-draw `extract()` experiment outside this review's read-only scope.
5. **Per-phase calibration of `m13-critic-2` on its own `1,974`-game validation set:** Checking per-phase `V - R` on the `50,877` validation windows (which weren't dumped to JSONL) would require a ~50k-window CPU forward pass exceeding time bounds; I measured per-phase `V - R` directly on the `405,502` dumped on-policy windows instead.
