# Neon's read of the second control's early kl rise (2026-12-01)

**Doc status:** Record. An independent read by Gemini 4 Neon (through `agy`, plan mode, files only) of the evidence on `m13-control2`'s rise in `kl_mu` and entropy over iterations 3 and 4. The brief listed six candidate explanations in no order and asked which the evidence leans toward. The launching session's verification is first; the review follows verbatim. Links of the form `scratch:neon-kl/…` point at the evidence bundle the session built from `metrics.jsonl` files, which is not kept; `data/runs/m13-control2-abl` holds the ablations themselves.

## Verification by the launching session

| Neon's claim | Checked how | Result |
|---|---|---|
| Dropping the X factor on the first control's iteration 3 cuts `kl_mu` by 52 to 58% (variants j and k), so 0.040 here is larger against the first control's 0.026 than it looks, and the 0.06 guard is about twice as loose as before. | The two variants' metrics: 0.0101 and 0.0042 at the end. | The measurement holds. The share at other iterations is not measured, so "about twice" is an inference from one iteration. |
| The corrected single temperature in the sampled surface decode is a dead path in this arm. | `model.py` lines 520 to 532; `sampling.py` `sampled_tasks`; the arm's `--temperature 1.0`. | Holds: surfaces are served greedy, and at temperature 1.0 the change is the identity. Hypothesis 3 is out. |
| `rho_clip` is the share of rows at or above the clip, so its fall is a symptom of the drift and not a larger update. | `rl.py` line 2405. | Holds. |
| Search off spiked four times, not twice, and the first control once (iterations 58 to 62). | Per-iteration means of `kl_mu` over both runs. | Holds, and more: search off's mean `kl_mu` is above 0.022 in 35 of 178 iterations, and its last four iterations (174 to 177) read 0.050, 0.042, 0.045, 0.055 with entropy at 0.174. **Search off's final checkpoint, the one its verdict was read on, was taken inside a spike.** |
| The rise is not a matter of step count: at 704 trajectories the full iteration reads 0.019 against 0.007 (replay only) and 0.005 (fresh only). | The three variants' rows. | Holds. |
| Variants m and o ran with the auxiliary weights on from step 0; p and q ran with them calibrated, and q is too short for them to switch on. | `chain4.sh`. | Holds. The four splits are all flat (0.0006 to 0.0032 at the end); o against q is two log rows and decides nothing. |
| No disagreement between the server's record and the trainer's rescoring: fresh rows start at a `kl_mu` of 0.0001 to 0.0002. | Variants h, m, o, first rows. | Holds. |
| Higher cosine between successive weight steps. | Not rechecked by Neon; it is this session's figure from 12-01. | Unverified by a second reader. |

**Where it leans.** Neon does not pick one. It leaves two standing: the loop's known spike arriving early, and a re-adaptation to the new jar's games that may have set the spike off. It rules out the decode mismatch, and speaks against the larger-gradient reading, a record-and-rescore bug, and pure noise in the strength read.

**Its proposed tests.** Iteration 3 retrained under two or three other shuffle seeds (trainer only, about 15 minutes of GPU): a cliff that moves or vanishes is batch-order instability, one that reproduces is the data. Then a second five-iteration seed of the arm from `iter-405`. Neither runs beside the live loop; both are routed in the running record.

**Its warning for the glances.** `kl_mu` can fall while the policy stays flattened, because replay ages out after four iterations. Recovery means choice entropy back near 0.10 and `rho_clip` above 0.60, with the read after iteration 9.

## The review, verbatim

### Bottom line

The evidence **does not cleanly discriminate** between the two leading explanations:
- **(4) The loop's known `kl_mu`/entropy spike (seen in `m13-nosearch`) arriving early**, and
- **(1) Re-adaptation / generation-side shift from the new jar (and possibly X-mask dynamics)** — or **(1) triggering (4)** early.

It **rules out (3)**, **speaks against (2)** as the direct iter-3 mechanism and **(5)** as a serve/trainer `logp` mismatch, and **speaks against (6)** as pure noise (some real temporary weakness is likely, even if the `-6.50pp` point estimate has noise on top).

**Is it a problem?** Right now it is a **watch-closely warning, not yet a proven failure**. Crucially, as shown below, `m13-control2`'s `kl_mu = 0.0404` is **worse relative to `m13-control`'s `0.026` peak than raw numbers suggest** because the X mask removed ~55–60% of baseline `kl_mu`, and the `--guard-kl 0.06` threshold was not scaled down to match. If `kl_mu` and `ent_choice` subside over iterations 5–7 and the iter-9 read recovers (as `m13-nosearch` recovered from its four spikes), it is benign; if `ent_choice` stays elevated (`>0.13`) even after replay ages out and `kl_mu` cools, the policy has genuinely flattened.

*(Live check: [loop.log](../../data/runs/m13-control2/loop.log#L3020-L3034) is still generating iteration 5 games at `190/480`; no `iter-005/train/metrics.jsonl` exists yet.)*

---

### 1. Comparability of `kl_mu` and `ent` (`m13-control` vs `m13-control2`)

**Verified in files** ([20-ablations.md](scratch:neon-kl/20-ablations.md), [10-control2-iters.md](scratch:neon-kl/10-control2-iters.md), [11-control-iters.md](scratch:neon-kl/11-control-iters.md), [12-nosearch-spikes.md](scratch:neon-kl/12-nosearch-spikes.md)):
- On the exact same `m13-control` iter-002 checkpoint and iter-000..003 stores (`j-olddata-newcode` vs `k-olddata-dropx`):
  - With X included (`j`): `ent_x ≈ 0.048–0.057` (~33% of total `ent ≈ 0.145–0.157`), `ent_choice ≈ 0.087–0.095`, `kl_mu` rises `0.00602 → 0.01006`.
  - With X dropped (`k`): `ent_x = 0.0`, `ent_choice ≈ 0.089–0.098`, `kl_mu` drops **52–58%** (`0.00602 → 0.00290` at step 0; `0.01006 → 0.00424` at step 16).
- In `m13-control2`, `ent_x ≈ 0.0006` and `gn_path_x ≈ 0.000–0.004`. Almost all of `kl_mu` and `ent` is on real decision heads (overwhelmingly `choice`).
- Meanwhile, `--ent-floor` was lowered (`0.08 → 0.05`) to compensate for removing X, but `--guard-kl 0.06` was left unchanged ([30-merge-control2.diff](scratch:neon-kl/30-merge-control2.diff)).

**Inferred:**
- `0.0404` on `m13-control2` is **not** comparable to `0.026` on `m13-control` — it is **larger, not smaller**, in real policy-head terms. At iter 3–4, `m13-control`'s non-X `kl_mu` was `~0.004` (`k`), so `m13-control2`'s iter-4 mean `0.0404` (last step `0.0626`) is roughly **~10×** `m13-control`'s iter-3/4 choice-head divergence, and likely **~3×** `m13-control`'s 65-iteration peak non-X `kl_mu`. Keeping `--guard-kl 0.06` makes the guard ~2× looser on choice-head drift than before.
- Conversely, comparing **deltas** rather than baselines makes `m13-control2` look strikingly like `m13-nosearch`'s spikes: in `m13-nosearch` iters 43→46, mean `kl_mu` jumped `0.016 → 0.052` (`+0.036`) and `ent` jumped `0.131 → 0.160` (`+0.029`); in `m13-control2` iters 2→4, mean `kl_mu` jumped `0.0046 → 0.0404` (`+0.036`) and `ent_choice` jumped `0.103 → 0.140` (`+0.037`).

---

### 2. Audit of the ablation table & variants `m`, `o`, `p`, `q`

**Verified in files** ([20-ablations.md](scratch:neon-kl/20-ablations.md), [chain.sh](scratch:neon-kl/chain.sh), [chain2.sh](scratch:neon-kl/chain2.sh), [chain3.sh](scratch:neon-kl/chain3.sh), [chain4.sh](scratch:neon-kl/chain4.sh), [m13-running-record.md](../../docs/design/m13-running-record.md#L400-L473)):
- Every end-of-iteration `kl_mu` cited in the running record matches `20-ablations.md` to 3 decimals (`a`: `0.02484`, `b`: `0.02820`, `c`: `0.03132`, `d`: `0.02374`, `e`: `0.02629`, `g`: `0.00667`, `h`: `0.00496`, `j`: `0.01006`, `k`: `0.00424`, `l`: `0.00547`).
- **Four methodological caveats the summary table omits:**
  1. `c-noaux` (`0.03132`) is **higher** than `a-asis` (`0.02484`), and `b-floor08` (`0.02820`) is slightly higher than `a-asis` — V-trace PG alone drives the rise; distill/alloc mildly restrain it, and lowering the entropy floor did not cause it.
  2. `k-olddata-dropx` kept `--ent-floor 0.08` after dropping X, which drove `ent_pen` up ~5× (`0.002 → 0.010`), yet `kl_mu` still fell to `0.00424`.
  3. **`chain4.sh` confound on `m`/`o` vs `p`/`q`:** `m` and `o` passed explicit `--distill-w 0.000295 --alloc-w 0.001666` (active from step 0), whereas `p` and `q` (like `j`, `k`, `l` in `chain3.sh`) passed `--distill-frac 0.05 --alloc-frac 0.02 --distill-calib-steps 50` (off for the first 50 optimizer steps = 200 trajs). Because `q` only has 190 trajs (47 steps), `q` ran with distill/alloc **completely off** (`distill_share`/`alloc_share` blank), while `o` had them on.
  4. `m` and `o` omit the 48 Monte Carlo heuristic trajectories (`m0`, `m1`), where seat isolation changed the opponent most (never tested in isolation).

**Interpretation of `m`, `o`, `p`, `q` (fresh iter-3 splits):**

| Variant | Arm / split | Trajs (log rows) | `kl_mu` start → end | `ent_choice` start → end | `rho_clip` start → end |
|---|---|---:|---|---|---|
| `m` | `control2` self-play (`s0..s5`) | 480 (6) | `0.00016 → 0.00217` | `0.0943 → 0.1103 → 0.0921` | `0.713 → 0.573` |
| `p` | `control` self-play (`s0..s5`) | 468 (6) | `0.00022 → 0.00533 → 0.00322` *(incl. X)* | `0.0886 → 0.1012` | `0.733 → 0.677` |
| `o` | `control2` plain-heur (`h0, h1`) | 192 (2) | `0.00022 → 0.00255` | `0.1066 → 0.1089` | `0.595 → 0.475` |
| `q` | `control` plain-heur (`h0, h1`) | 190 (2) | `-0.00018 → 0.00057` | `0.1048 → 0.0958` | `0.618 → 0.659` |

- **Verified:** Self-play alone (`m`) is calm (`kl_mu` stays `≤0.0022`, `ent_choice` returns to `0.092`). Heuristic-seat games on `control2` (`o`) jump to `kl_mu = 0.00255` and drop `rho_clip` to `0.475` in just 20 optimizer steps (`traj 64 → 144`), >10× `m` at the same step (`0.00024`) and >4× `q` (`0.00057`, despite `q` carrying X and having aux off — note `c-noaux` suggests aux-off pushes `kl_mu` *up*, so the confound works against `o > q`, not for it).
- **Inferred:** `o` vs `q` is a suggestive hint that the new-jar heuristic games push the policy harder per step than old-jar heuristic games, **but 192 trajs (2 log rows) is far too small to treat as conclusive**, and the 48 MC-heuristic games (`m0, m1`) weren't tested at all.

---

### 3. Why the rise requires fresh games and replay together (`a-asis` vs `g` and `h`)

**Verified in files** ([20-ablations.md](scratch:neon-kl/20-ablations.md), [rl.py](../../anvil/training/rl.py#L2289-L2318)):
- This is **not** just "twice as many steps" (`1424` vs `704` trajs). At the **exact same step count (`traj = 704`, 176 optimizer steps)**:
  - `g-no-i003` (replay `i000..i002` only): `kl_mu = 0.00667`, `ent_choice = 0.10587` (flat all epoch: `0.0051–0.0074`).
  - `h-only-i003` (fresh `i003` only): `kl_mu = 0.00496`, `ent_choice = 0.11016` (`rho_clip` fell `0.713 → 0.489`).
  - `a-asis` (replay + fresh): **already** at `kl_mu = 0.01892`, `ent_choice = 0.12209` at `traj = 704`, and `kl_mu = 0.02681`, `ent_choice = 0.13992` one window later (`traj = 784`).
- In `a-asis`, steps 0–4 (`traj ≤ 384`) are completely flat (`kl_mu = 0.0037–0.0050`, `ent_choice = 0.095–0.106`), then takeoff begins abruptly at step 5 (`traj 464`: `0.0072 → 0.0124 → 0.0141 → 0.0189 → 0.0268`). The same mid-iteration cliff appears in `m13-nosearch` spikes (e.g. iter 44 steps 10→16: `0.016 → 0.043`; iter 101 steps 7→15: `0.013 → 0.063`).
- `RlTrajectories` shuffles `schedule` with `--seed 3` before sharding across 12 workers, so changing `--store` changes the entire mini-batch ordering across the epoch.

**Inferred:**
Two separate effects must be distinguished:
1. **Metric geometry explains `kl_mu` amplification, NOT `ent_choice`:** For a policy update `δ` from `π_2`, fresh `KL(π_2 || π_2 + δ) ≈ ½‖δ‖²` (`0.005 ⇒ ‖δ‖ ≈ 0.10`), while replay `KL(μ_old || π_2 + δ) ≈ ½‖(π_2 − μ_old) + δ‖²` has a linear cross-term when `δ` aligns with prior drift `π_2 − μ_old` (`0.0072 ⇒ ‖π_2 − μ_old‖ ≈ 0.12`, giving `½(0.12 + 0.10)² ≈ 0.024`).
2. **Real policy-weight divergence explains `ent_choice`:** `ent_choice` depends on `π` alone, not `μ`, yet `a-asis` drove `ent_choice` to `0.140` by `traj = 784` while `g` (`0.106`) and `h` (`0.110`) barely moved. Because `a`, `g`, and `h` ran at a single seed (with different shuffle orders), the data **cannot tell** whether this super-additive jump is:
   - a genuine **replay + fresh V-trace feedback** (once `π` starts moving on fresh games, replay rows where `π` moved away from `μ` get `ρ < 1` damping on high-prob actions while rare actions stay at `ρ = 1`, interacting with slightly negative mean advantage `reward − v0 ≈ −0.03` to `−0.045` in iters 3–4 to flatten `choice`), **or**
   - **batch-order / AdamW instability** triggered around step 100–140 by a particular high-gradient burst in `a-asis`'s shuffle — the same mechanism that triggers `m13-nosearch`'s mid-iteration cliffs.

---

### 4. Assessment of the six candidate explanations

1. **Transient re-adaptation to the new jar + X mask — Moderate support, co-leading (or trigger for #4).**
   - *For:* `j`/`k` on old-jar data show no rise; `o` vs `q` hints heuristic-seat games on the new jar push harder per step; iter-405's baseline really did drop `-1.05pp` / `-1.2pp` against the new jar's heuristics ([ADR-0138](../../docs/decisions/ADR-0138-m13-rollout-seat-isolation-pin.md)); the running record also reports higher inter-iteration step cosines (`0.25–0.34` vs `0.01–0.22`, *not independently recomputed here*).
   - *Against / gap:* Doesn't obviously explain why re-adapting to a 1pp opponent shift should inflate `ent_choice` by +47% (`0.095 → 0.140`) or happen as an abrupt mid-epoch cliff at iter 3 step 5.

2. **Larger effective PG on casts via X mask changing V-trace clipping — Spoken against as the direct cause.**
   - *Verified:* Mathematically, removing independent `logp_x` noise from `ρ = min(1, r_other · r_x)` can reduce Jensen damping on casts, **but** empirically `k-olddata-dropx` vs `j-olddata-newcode` **reduced** `mean_abs_pg_per_traj` by 26% (`0.008115 → 0.006034`) and cut `kl_mu` by 58% (`0.01006 → 0.00424`), and `gn_pg` in `m13-control2` (`0.033–0.097`) is smaller than in `m13-control` (`0.041–0.164`). Also note `rho_clip` in `rl.py` is `(rho >= 1.0).mean()`, so `rho_clip` dropping (`0.71 → 0.46`) is a *symptom* of `logp_pi` falling below `logp_mu` as `kl_mu`/entropy rise, not evidence of larger updates.

3. **Mismatch from corrected sampled surface decode — Ruled out.**
   - *Verified:* In [model.py](../../anvil/policy/model.py#L525-L535), the temperature fix only executes when `noise is not None`. In [server.py](../../anvil/bridge/server.py#L724) and [sampling.py](../../anvil/policy/sampling.py#L43-L60), `surf_*` tasks are excluded from `sampled_tasks()` (`make_noise` never populates `"surf"`), and `m13_arms.sh` runs `--temperature 1.0` where `lg / 1.0 == lg`. The changed path is completely dead in this arm.

4. **The loop's known `kl_mu`/entropy spike arriving early — Strong contender, co-leading with #1.**
   - *Verified:* [13-per-iteration-means.md](scratch:neon-kl/13-per-iteration-means.md) and [12-nosearch-spikes.md](scratch:neon-kl/12-nosearch-spikes.md) show `m13-nosearch` had **four** spikes (iters 32–34, 45–46, 101–103, 164–167/174–177), and `m13-control` had a smaller one at iters 58–62. Every signature matches `m13-control2` iters 3–4: mid-iteration cliff, identical deltas (`Δkl_mu ≈ +0.036`, `Δent ≈ +0.030–0.037`), `rho_clip` dropping to `~0.46–0.50`, normal `v`/`pg`/`rej`.
   - *Gap:* Does not explain why it fired at iter 3 here (vs iter 32+ in `m13-nosearch` and iter 58 in `m13-control`) unless either it is bad luck or #1/#2 lowered the threshold for triggering it.

5. **Bug in trainer-server agreement or replay path — Strongly spoken against for `logp` agreement; no bug found in diff.**
   - *Verified:* Audit of [30-merge-control2.diff](scratch:neon-kl/30-merge-control2.diff), [featurize.py](../../anvil/bridge/featurize.py#L455-L470), [server.py](../../anvil/bridge/server.py#L1060-L1150), [sampling.py](../../anvil/policy/sampling.py#L165-L210), [rl.py](../../anvil/training/rl.py#L2040-L2215), and [search_join.py](../../anvil/training/search_join.py#L290-L360) shows consistent X-masking (`option_has_x` → `cand_has_x`), attack-target self-masking (`ent_atgt ≈ 0.0002`), and replay loading. Empirically, `tripwire_viol = 0` in iters 0, 2, 3, 4 (`1` in iter 1) and fresh step-0 `kl_mu` is `0.00009` (`h`), `0.00016` (`m`), `0.00022` (`o`) — ruling out any systematic serve/trainer `logp` skew.

6. **Strength read is noise — Unlikely as pure noise.**
   - *Verified:* [arms-report.json](../../data/training/m13-control2/iter-004/arms-report.json) shows 0 crashes, normal caps (4–5) and vetoes (1.67%/2.01%), with paired `-6.50 ± 2.22pp` (`t = -2.93`, two-sided `p ≈ 0.003`) **and** an identical drop with lookahead (`iter004la = 0.5150`, `206/400`).
   - *Inferred:* With `ent_choice` inflated +47% (shrinking margins between top actions so argmax flips more easily), iter 4 is very likely genuinely weaker right now, even if the true deficit is closer to 3–5pp than 6.5pp.

---

### 5. What to look at in iterations 5+

1. **Shape of `kl_mu` AND `ent_choice` together (iters 5–8):**
   - `kl_mu` peaking around iter 5–6 and dropping back `<0.015` within ~3 iters **while `ent_choice` also returns toward `0.095–0.110`** and `rho_clip` recovers `>0.60` → matches `m13-nosearch`'s self-healing spikes (#4) or a brief transient (#1).
   - **Watch for a false recovery:** because replay expires after 4 iterations, `kl_mu` can fall back down simply because `μ` catches up to a newly flattened `π`. If `kl_mu` falls while `ent_choice` stays `>0.130` (and `rho_clip` stays low), the policy has stayed degraded.
   - `kl_mu` climbing to the `0.06` guard (or oscillating upward every iter) → ongoing instability / runaway entropy, not a 3-iter transient.
2. **Iter-9 in-loop read (`iter009` and `iter009la`):** Recovery toward `~0.56–0.58` separates a transient spike from persistent damage (especially paired with `ent_choice` returning to `~0.10`).
3. **Per-head `ent_*` and `gn_path_*` + `v0 - reward` gap:** Confirm drift remains confined to `choice`/`trunk` and check whether `v0 - reward` (which widened to `+0.045` in iter 4) shrinks back toward `0`.

---

### 6. Cheapest experiments to separate the leading two (#1 vs #4)

- **Cheapest immediate check (trainer-only, ~15 min GPU, zero game generation):**
  1. Rerun `a-asis` on iter 3 with **2–3 different `--seed` values** (keeping all stores identical). If the step-5 cliff disappears or shifts erratically across seeds, the iter-3 takeoff is a stochastic batch-order/AdamW instability (#4-like); if every seed reproduces `kl_mu ≈ 0.025` and `ent_choice ≈ 0.13–0.14`, it is a deterministic property of the iter-0..3 data distribution (#1-like).
  2. While running trainer-only checks, also test `m0, m1` (MC-heuristic fresh stores) and rerun `o` vs `q` with matched `--distill-w`/`--alloc-w` flags (removing the `chain4.sh` confound).

- **Cheapest generation-side experiment separating #1 from #4 (~6.5h, 5 iterations):**
  - Run **one fresh 5-iteration seed of `m13-control2`** from `iter-405` (different game/train seed).
    - Under **(1) deterministic re-adaptation to the new jar/X-mask**, the iter 3–4 rise in `kl_mu` and `ent_choice` will recur on the same timescale (~iters 2–5).
    - Under **(4) early random arrival of the loop's known spike**, a second 5-iteration seed will almost certainly stay calm (`kl_mu < 0.01`, `ent_choice ~ 0.10`), just as `m13-nosearch` stayed calm for its first 31 iterations and `m13-control` for its first 57.
  - *(Only if the second seed reproduces the rise at iters 3–4)*: run 5 iterations of **new code + old jar** (or new jar with X-mask disabled) to split the jar change from the X mask.
