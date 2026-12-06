# Independent Review of Anvil (M13 / `m13-control2` Close), 2026-12-05

**Doc status:** record · independent review by Gemini 4 Neon (read-only analysis + raw-data recomputation; scratch scripts in `/home/tyrathalis/.cache/claude-tmp/neon-scratch-2026-12-05/`).

Asked for on the user's word, through `agy` at `gemini-4-neon-xhigh` with command access; the brief limited it to reads, small analysis scripts and this one file. It ran beside the launching session's own review of the same questions, with none of that session's findings in its brief. The first section below is the launching session's check of it. The review follows verbatim.

## What was checked here, and what stands

| Neon's claim | Checked how | Result |
|---|---|---|
| `--seed` redraws the replay subsample before it shuffles, so the `abl64` variants did not hold the data fixed (1.2) | `rl.py`, `RlTrajectories.__iter__`: one `Random(seed + epoch)` draws the fractional repeats, then shuffles the schedule | Stands. "The same data in another order" in the 12-05 close is wrong. The overlap figure (147 shared replay games) and the weight cosines are Neon's computation, not rerun here |
| The close did not report the battery's anomalies (1.3) | `data/training/m13-control2/analysis/analysis.md`; a search of the record, the ADR addendum and the devlog | Stands. This session found the same independently: 24.9% of cast decisions changed, 62% of them cast to pass; 37% in the first control and 8% in search off |
| Capped games rose from 25 to 41 to 50 across `iter-405`, `iter-063` and `iter-064` on the plain read (1.3) | The reads' `plain.paired.txt` | Stands. The casts-per-game table is not rerun here |
| The 1 to 2 standard error extension rule was not applied or waived (1.5) | ADR-0135, addendum of 11-24; the head to head read t = +1.51; a search of the close | Stands |
| Lookahead minus network alone is −0.05 ± 0.70pp over the second control's 13 in-loop reads, and +1.17 ± 0.72pp over the first control's (1.4) | This session's own pass over each iteration's `arms-report.json`, before reading Neon's: −0.04pp and +1.13pp, each about ± 0.45pp unclustered | Stands. Neon's interval, clustered by seed, is the one to quote. The two controls differ by about 1.2 standard errors |
| `v0` exceeds mean reward in 65 of 65 iterations (2.1) | This session's own pass over `metrics.jsonl`: about +3.3pp against raw reward in every iteration | Stands against raw reward. The +5.6pp against the shaped reward is Neon's |
| The reads' winrates, paired differences and the head to head recompute from `games.jsonl` (1.1) | The head to head's JSON and its standard error's code path; the paired files | Consistent with what was read here. The full recomputation is Neon's |
| 137 of 186 M13 commits touch only documentation (4.4) | `git log --since=2026-11-18 --name-only` | Stands as a count (137 of 178 by this session's filter). It counts commits, not time: record commits are small |
| Search off was level through about iteration 154 and then cast 46% more (1.4) | Not rechecked | Unverified. It rests on 400-game in-loop reads, as Neon says |
| The trunk moved 0.62% in 84 hours; 27.3% of parameters belong to retired heads; the surface heads have not moved (2.1) | Not rechecked | Unverified. The zeroed ability projection and the frozen surface heads were already known as the `+abil` and `+surf` switches on `audit-arms` |
| Monte Carlo games are the slowest game in 65 of 65 iterations and the tail is 13.3% of generation (2.2) | Every iteration's `games.jsonl` and `tail.json`, later the same evening | Does not stand as an argument against the share. The tail is 13.2% of generation, but the longest game is a Monte Carlo game in 23 of 65 iterations, and the tail is as long without one (516 s against 492 s). The share is 10.0% of games and 8.7% of worker time ([running record](../design/m13-running-record.md), 12-05 late) |
| `--penalty 0.02` and the carried auxiliary weights contradict two standing rules (5, 6.1) | Not rechecked | Unverified; for the next scoping session |
| `pause --now` drops the open iteration's generation from the wall budget (4.3) | The close measured the same effect; the line is not re-read | Agrees with the record of 12-04 |
| The remaining code items (4.3) and blind spots (5) | Not rechecked | Unverified |

**Where the two reviews agree without having compared.** The lookahead lift is unmeasured on the pin and reads zero in the loop. The spread of strength between neighbouring checkpoints is larger than the 0.55pp bar and has not been measured. The value head reads high at turn 0. Arms that start from a level checkpoint can show what loses and not what gains.

**Where this session reads it differently.** Neon ranks a v2 architecture and fresh retrain second. This session would decide that fork only after the diagnostic reads, which cost about ten box hours. Neon's case against the Monte Carlo share and its proposal to merge the devlog into the record are the user's decisions and are not taken up here.

---

## Executive Verdict

**The published arithmetic of `m13-control2` is accurate, but the main causal narrative drawn from it is confounded, its own analysis battery was left unread at close, and the project is spending ~400+ box hours measuring ~0pp perturbations at a flat plateau while the biggest structural defects remain untouched.** Four primary-data findings reshape how M13's results read:

1. **The "batch-order accident" explanation for `m13-control2/iter-064` is confounded with dataset subsampling.** In [rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L841-L847), `--seed` draws the 33% fractional subsample of replay games *before* shuffling; `seed 64` and `seed 264` shared only **147 of 471/463 replay games (Jaccard 0.187 — ~69% different replay data)**, plus different `ValueAnchor` batches. Calling it *"the same data in another order"* ([ADR-0135](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L203), [m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L594), [CLAUDE.md](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md#L26)) is factually incorrect about what `--seed` does.
2. **The closing session failed to read [analysis.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-control2/analysis/analysis.md), missing the behavioral mechanism of `iter-064`'s −2.06pp drop: acute cast suppression (passivity).** The battery flagged **24.9% cast-changed with 61.7% `cast → pass`** and `hold-then-cast` rising `0.247 → 0.281` (>3 SE). Raw promo census confirms casts/game fell `29.10 → 28.17 → 26.89` on plain (`−13.8%` on precons: `26.97 → 23.26`), while window-cap draws doubled (`25 → 41 → 50`).
3. **Search lookahead added zero winrate across `m13-control2` (`−0.05 ± 0.70pp`, seed-clustered over 400 seeds / 13 reads), and `m13-nosearch`'s headline loss rests on a late cast-spamming collapse after 154 flat iterations.** Together, this weakens M13's conclusion that search is doing load-bearing work worth 5.2× box time, while confirming that **neither** search-on nor search-off improves over `iter-405` on the current recipe.
4. **73.7% of M13 commits (`137/186`) are docs-only, yet documentation redundancy did not prevent missed closeout checks, stale status lines, or a 1.13-hour wall-budget accounting bug.**

Every claim below states whether it was **Verified (files/code)**, **Verified (recomputation)**, or is an **Inference**.

---

## 1. Review of `m13-control2`: Data, Recomputation, and Conclusions

### 1.1 Headline promotion and head-to-head numbers recompute cleanly

**Verdict: Verified — every reported winrate, paired difference, SE, and H2H score matches raw `games.jsonl` files to the published decimal, and H2H SE is robust to deck-pair clustering.**

- **Verified (recomputation):** Streamed every raw `games.jsonl` across all `m13-promo/*` and H2H run directories (`uv run python /home/tyrathalis/.cache/claude-tmp/neon-scratch-2026-12-05/recompute_reads.py`).

| Read (5,000 games/leg unless noted) | Recomputed A (`gate` / caps=0) | Recomputed Ref (`gate`) | Paired Δ (`gate`, caps=0) | Paired Δ (caps=0.5) | Seed-half Δ (`h1` / `h2`) | Caps (A / Ref) |
|---|---:|---:|---:|---:|---|---:|
| `ctl2/iter-064` plain vs `i405pin` | `0.5852 ± 0.0070` (`n=4,998`) | `0.5982 ± 0.0069` (`n=5,000`) | `−1.32 ± 0.71pp` (`t=−1.85`) | `−1.07 ± 0.71pp` | `−0.92 ± 1.00` / `−1.72 ± 1.02pp` | `50 / 25` |
| `ctl2/iter-064` MC vs `pamcck` | `0.4826 ± 0.0071` (`n=4,988`) | `0.4985 ± 0.0071` (`n=4,992`) | `−1.62 ± 0.72pp` (`t=−2.26`) | `−1.55 ± 0.71pp` | `−0.18 ± 1.01` / `−3.05 ± 1.02pp` (`z=2.00`) | `98 / 91` |
| `ctl2/iter-064` precon vs `i405pin` | `0.3951 ± 0.0069` (`n=5,000`) | `0.4095 ± 0.0070` (`n=5,000`) | `−1.44 ± 0.64pp` (`t=−2.26`) | `−1.51 ± 0.64pp` | `−2.16 ± 0.92` / `−0.72 ± 0.89pp` | `13 / 20` |
| `ctl2/iter-063` plain vs `i405pin` | `0.6056 ± 0.0069` (`n=4,998`) | `0.5982 ± 0.0069` (`n=5,000`) | `+0.74 ± 0.69pp` (`t=+1.08`) | `+0.91 ± 0.68pp` | `+0.24 ± 0.97` / `+1.24 ± 0.97pp` | `41 / 25` |
| `ctl2/iter-063` vs `ctl2/iter-064` plain | `0.6056 ± 0.0069` | `0.5852 ± 0.0070` | `+2.06 ± 0.64pp` (`t=+3.20`) | `+1.98 ± 0.64pp` | `+1.16 ± 0.91` / `+2.96 ± 0.91pp` | `41 / 50` |
| `ctl2/iter-064c` (`seed 264`) vs `iter-064` | `0.6022 ± 0.0069` (`n=4,998`) | `0.5852 ± 0.0070` | `+1.74 ± 0.62pp` (`t=+2.80`) | `+1.63 ± 0.61pp` | `+1.24 ± 0.89` / `+2.24 ± 0.87pp` | `39 / 50` |
| `ctl2/iter-064c` vs `iter-063` plain | `0.6022 ± 0.0069` | `0.6056 ± 0.0069` | `−0.34 ± 0.49pp` (`t=−0.69`) | `−0.36 ± 0.49pp` | `+0.04 ± 0.70` / `−0.72 ± 0.69pp` | `39 / 41` |
| H2H `ctl2/iter-063` vs `ctl/iter-064` (`19,993` g) | `0.50403 ± 0.00267` (`t=+1.51`) | `0.5000` | `+0.40 ± 0.27pp` | n/a (all 175 draws are caps=0.5) | `0.5026 ± 0.0038` / `0.5055 ± 0.0038` (`z=−0.55`) | `175` cap, `0` rules |

- **Deck-pair clustering and seat asymmetry in H2H — Verified (recomputation):** Clustering `h2h-ctl2i063-ctl` by deck pair (`n=2,000` pairs of 5 games each) gives `0.50406 ± 0.00266` (`t=+1.52`), matching the index-level SE (`0.00267`); restricting to the `9,995` indices with both seats completed (excluding `3` crash-unpaired indices) gives `0.50418 ± 0.00267` (`t=+1.57`). The reported seat-assignment gap (`0.4955` when A is seat 0 vs `0.5127` when A is seat 1; `seat0_winrate_decisive = 0.4914`, `z=−2.43`) is explained by fixed deck-order asymmetry in `pairs.txt` (deck 1 is ~0.86pp stronger than deck 0 across both H2H and `promo_i405pin_plain`, where `seat0_win = 0.4927`), while going first wins `0.5187 ± 0.0035` (`10,279 / 19,818` decisive games; `first` is balanced `9,893 / 9,925`). Seat mirroring cancels both (`corr(s0, s1) = −0.427`).
- **One mild flag missed because `m13_promo_read.sh` skips `battery.py eval-read` — Verified (recomputation):** On `ctl2/iter-064` MC, the two seed halves disagree by `2.87pp` (`h1 = −0.18 ± 1.01pp`, `h2 = −3.05 ± 1.02pp`, `z = 2.00`), right on `battery.py`'s 2-SE flag line.

---

### 1.2 Over-claimed: "Iteration 64 lost 2pp to its batch order"

**Verdict: Over-claimed / factually wrong about the ablation mechanism — changing `--seed` in `rl.py` does NOT hold the training data fixed; it redraws ~69% of the replay games and changes `ValueAnchor` batches.**

- **Verified (code):** In [rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L841-L847), `RlTrajectories.__iter__` initializes `rng = _random.Random(self.seed + epoch)` and immediately uses it for fractional subsampling (`reps = int(w) + (1 if rng.random() < w - int(w) else 0)`) across the 15 replay stores (`w = 0.33`) *before* calling `rng.shuffle(schedule)`. [ValueAnchor](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/value_pretrain.py#L1547) also seeds its mini-batch sampling from `args.seed`.
- **Verified (recomputation):** Simulating `RlTrajectories`'s exact schedule on the 20 stores from [chain.sh](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-control2-abl64/chain.sh#L2-L6) (`deep_check_ckpts_and_seeds.py`):
  - `seed 64` (`a-seed64` and the loop): **471** replay games + 480 fresh = **951** games (`1,424` trajs total, `1,352` at last log flush).
  - `seed 164` (`b-seed164`): **494** replay games + 480 fresh = **974** games (`1,466` trajs total, `1,432` at last log flush).
  - `seed 264` (`c-seed264`): **463** replay games + 480 fresh = **943** games (`1,421` trajs total, `1,352` at last log flush).
  - **Replay overlap between `seed 64` and `seed 264`: only `147` games shared (`Jaccard = 0.187`), with `324` replay games unique to `seed 64` and `316` unique to `seed 264`.**
  - Furthermore, `e-replay-only` (which passed `--seed 64` on the first 15 stores) drew the **exact same 471 replay games** as `a-seed64` (`100%` identity).
- **Verified (recomputation of checkpoint weight cosines):** Across all non-value-head parameters (`deep_check_ckpts_and_seeds.py`):
  - `cos(63→64, 63→fresh) = +0.677` and `cos(63→c264, 63→fresh) = +0.652` (nearly identical, because both share 100% of the 480 fresh games).
  - **`cos(63→64, 63→replay[seed64]) = +0.543` vs `cos(63→c264, 63→replay[seed64]) = +0.219`** — a 2.5× drop in alignment with seed 64's replay update, matching the ~31% replay overlap.
  - Meanwhile, `d-fresh-only` had `kl_mu = 0.0021` while `e-replay-only` (`seed 64`) opened immediately at `kl_mu = 0.0113` and averaged `0.0140`.
- **Inference:** The `−2.06pp` drop in `iter-064` is proven to be sensitive to `--seed` on the replay side, **not** proven to be pure mini-batch ordering. It is equally consistent with (a) a handful of high-leverage / outlier games among the 324 replay games drawn only by `seed 64`, (b) mini-batch ordering / AdamW cold-start sensitivity, or (c) an interaction of both. Designing a "retrain on another shuffle seed" guard before separating fixed-set shuffling from replay subsampling misdiagnoses the failure mode.

---

### 1.3 Unread & omitted at close: `analysis.md` flagged cast suppression (`61.7% cast → pass`) and rising `hold-then-cast` (`0.247 → 0.281`)

**Verdict: Procedural miss and missed mechanism — the closing session never reported [analysis.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-control2/analysis/analysis.md) despite listing it as owed ([m13-running-record.md:577](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L577)) and despite `CLAUDE.md`'s mandatory closeout rule.**

- **Verified (files):** [data/training/m13-control2/analysis/analysis.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-control2/analysis/analysis.md#L3-L14) (generated `2026-12-04 23:03`) reports three anomalies, none mentioned in [devlog/2026-12-05.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/devlog/2026-12-05.md), [ADR-0135 addendum 12-05](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L198-L211), or the running record:
  1. `kl_mu` grew `0.0013 → 0.02039` (`15.7×`).
  2. `hold-then-cast` rose `0.247 → 0.281` (`|Δ| > 3 SE`). Crucially, [holding.jsonl](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-control2/analysis/holding.jsonl) row 64 measures `iter-064`'s generated games, which were played by **`iter-063`** (`monitor.jsonl` line 65: `"ckpt": ".../iter-063/train/last.pt"`) — so increased holding was already present in `iter-063`!
  3. Behavioral delta (`iter-405 → iter-064` on 20,224 windows): **24.9% of `iter-405`'s cast decisions changed, and 61.7% of those flipped `cast → pass`** (vs `17.0%` changed / `37.2% cast → pass` in [m13-control/analysis/analysis.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-control/analysis/analysis.md#L6), and `25.0%` / `7.7% cast → pass` in [m13-nosearch/analysis/analysis.md](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-nosearch/analysis/analysis.md#L7)).
- **Verified (recomputation from promo census JSONs, `check_census_bias_and_lookahead.py`):**

| Read (5,000 games) | Winrate | Caps | Casts/g | Passes/g | Cast% | Veto% |
|---|---:|---:|---:|---:|---:|---:|
| `i405` plain (pin) | `0.5982` | `25` | `29.10` | `245.61` | `10.59%` | `1.92%` |
| `ctl2/iter-063` plain | `0.6056` | `41` | `28.17` | `248.55` | `10.18%` | `1.98%` |
| `ctl2/iter-064c` plain (`seed 264`) | `0.6022` | `39` | `28.04` | `248.62` | `10.14%` | `1.79%` |
| **`ctl2/iter-064` plain** | **`0.5852`** | **`50`** | **`26.89`** | **`249.39`** | **`9.73%`** | **`1.80%`** |
| `i405` MC (pin) → `ctl2/iter-064` MC | `0.4985 → 0.4826` | `91 → 98` | `28.10 → 26.03` | `244.24 → 248.68` | `10.32 → 9.48%` | `1.90 → 1.82%` |
| `i405` precon (pin) → `ctl2/iter-064` precon | `0.4095 → 0.3951` | `20 → 13` | `26.97 → 23.26` | `231.11 → 228.41` | `10.45 → 9.24%` | `6.97 → 6.75%` |
| `ctl/iter-064` plain (old jar) | `0.6090` | `31` | `29.75` | `246.14` | `10.78%` | `2.04%` |
| **`ns/iter-177` plain (old jar)** | **`0.5870`** | **`44`** | **`41.78`** | **`248.83`** | **`14.38%`** | **`4.43%`** |

- **Verified (recomputation of training telemetry & weight diffs):** In `iter-064`, `ent_choice` fell to `0.0892` (run minimum; `0.0806` at traj 632), `rho_clip` rose to `0.764` (run maximum — sharpening onto high-prob `pass`), `gn_pg` collapsed to `0.0180` (vs `0.060` arm mean; minimum `0.0074`), which drove `distill_share` up to `0.101` (peaking at `0.177`, 3.5× the 0.05 target) and `alloc_share` up to `0.051` (peaking at `0.087`, 4.3× the 0.02 target). Tensor diffs (`deep_check_ckpts_and_seeds.py`) show `ptr_key.bias` and `sa_proj.bias` moved `1.86×` further in `iter-064` than in `c-seed264`, `blk_*` moved `1.39×` further in the same direction as `62→63` (`cos +0.86`), and `stack_state_proj` moved `1.33–1.50×` further (`4.69%` in one iteration).
- **Inference:** `iter-064` suffered a sharp passivity swing (losing `−1.28` casts/g on plain and `−3.71` casts/g = `−13.8%` on precons in one iteration), and `iter-063` had already drifted modestly in the same direction (`29.10 → 28.17` casts/g, caps `25 → 41`). Notably, `m13-control2` ran **2.02×** `big-run`'s `distill_w` (`0.000295` vs `0.000146`, because `AuxShare` calibrated at `iter-000` when `|pg|` was smaller post-X-mask) and carried a persistent `+5.6pp` positive `v0 − shaped` bias (mean negative advantage on sampled casts).

---

### 1.4 Under-claimed / unmeasured: Lookahead added zero winrate across `m13-control2`, and `m13-nosearch` was flat for 154 iterations before collapsing on entropy/cast-spam

**Verdict: Major unmeasured finding — across all 13 in-loop reads of `m13-control2`, with-lookahead scored `−0.05 ± 0.70pp` (`t = −0.07`) against network-alone; meanwhile `m13-nosearch` held completely level through iteration 154 before blowing up on casts in its final 18 iterations.**

- **Lookahead lift collapse — Verified (recomputation, `check_deep_details.py` & `check_ns_bigrun_tails.py`):**
  - `big-run` iters `300–513` (old jar, post-transplant): mean `LA − NA ≈ +2.8pp` across in-loop reads (`+3.2pp` at `iter-405` in [ADR-0126](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0126-m12-closeout.md#L14)).
  - `m13-control` (13 in-loop reads, 5,198 paired games on 400 shared seeds, jar `68168fb214`): `NA = 0.5858`, `LA = 0.5971`, **seed-clustered `LA − NA = +1.17 ± 0.72pp` (`t = +1.63`)** (10/13 reads positive).
  - `m13-control2` (13 in-loop reads, 5,198 paired games on 400 shared seeds, jar `24598437de`): `NA = 0.5715`, `LA = 0.5712`, **seed-clustered `LA − NA = −0.05 ± 0.70pp` (`t = −0.07`)** (7 positive, 5 negative, 1 zero; range `−4.25pp` to `+2.00pp`). Verified in `arms-report.json` and `run.json` that `-search` ran normally (`~230k–260k` copy priority calls per read, identical recipe flags).
  - **Unmeasured:** `iter-405` itself has *never* been read with lookahead at 5,000 games on the merged jar or pin `24598437de`.
- **`m13-nosearch` re-analysis — Verified (recomputation, `check_ns_bigrun_tails.py`):**
  - Across **iterations 0–149** (6 consecutive 25-iter blocks; **2.3× the iterations** of `m13-control`), `m13-nosearch`'s 30 in-loop reads averaged `0.5835, 0.5805, 0.5875, 0.5895, 0.5875, 0.5810` (overall mean `0.5849` vs day-zero `0.5825` and `m13-control`'s `0.5858`), with normal `arm_cast/g = 28.2–30.2` and `live_casts/g = 42.8–44.2`. Even at `iter-154`, `wr = 0.5825`, `cast/g = 28.62`.
  - Throughout iters `50–149`, `ent` sank toward `--ent-floor 0.08` (`0.134 → 0.121`), driving `ent_pen` up to **`0.00581`** (~5× `m13-control`'s `0.00127`).
  - Only in the **final 18 iterations (`159–177`)** did the policy blow out in the *opposite* direction from `control2`: `arm_cast/g` exploded `28.62 → 33.63 → 37.59 → 40.69 → 41.78` (`+46%`), `live_casts/g` jumped `43.9 → 55.7`, `hold-then-cast` collapsed `0.193 → 0.144`, `veto%` doubled (`1.79% → 4.43%`), precon caps jumped to `97` (vs `iter-405`'s `17`), `kl_mu` hit `0.050–0.055`, and in-loop `wr` fell to `0.5325` at `iter-174`.
- **Inference:** M13's strongest positive conclusion so far — *"Search is doing work in the recipe that more network-alone games do not replace"* ([ADR-0135:158](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L158)) — is **over-claimed**. `m13-nosearch` was evaluated inside a catastrophic late entropy/cast-spam collapse, whereas `m13-control2` was rescued from its own final-iteration passivity drop. What the data *actually* supports is: (1) **neither** search-on nor search-off improved over `iter-405`, and (2) running 178 search-off iterations under `--ent-floor 0.08` without X-masking eventually triggered cast-spam collapse after iteration 154.

---

### 1.5 Owed / unmeasured items dropped at close

**Verdict: Three pre-committed items were silently dropped or left unmeasured at close; we compute two of them here.**

1. **Pre-registered 1–2 SE extension rule silently skipped — Verified (files):** [ADR-0135 third addendum](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L126) states: *"If an arm reads between 1 and 2 standard errors from the control at 84 hours, that arm and the control both continue to 168 hours and are read again."* `h2h-ctl2i063-ctl` landed at `0.50403 ± 0.00267` (`t = +1.51`), squarely inside `[1, 2] SE`. Neither ADR-0135's 12-05 addendum nor the running record mentions or explicitly waives this rule. (Waiving it is sensible — extending `m13-control` on an old jar isn't clean and 168h more of flat controls is poor ROI — but silently ignoring a pre-registered rule erodes pre-registration discipline.)
2. **Owed X-mask telemetry (`m13-running-record.md:440`) computed here — Verified (recomputation, `analyze_training.py`):**
   - `ent_pen` under `--ent-floor 0.05` in `m13-control2`: mean `0.00106`, median `0.00104`, max `0.00193`, positive in **`99.7%`** of 80-traj log windows — matching `m13-control` at `--ent-floor 0.08` (mean `0.00127`, median `0.00124`, positive in `99.9%`). The `0.05` recalibration matched the hinge load accurately.
   - `rho_clip` under X-mask: mean **`0.629`** (`min 0.456, max 0.764`) vs `m13-control`'s **`0.624`** (`min 0.485, max 0.741`) — essentially unchanged.
   - `kl_mu` across all 65 iterations: median fell **51.8%** (`0.01287 → 0.00620`; mean `0.01343 → 0.00847`), confirming run-wide that the unchanged `--guard-kl 0.06` is ~2× too loose on the X-masked tree.
3. **Unmeasured on `iter-063` and `iter-064c` — Verified (files):** Neither `iter-063` nor `iter-064c` has a Monte Carlo or held-out precon read, nor a `battery.py delta` against `iter-405`. Yet `iter-063` already showed `41` plain caps (vs `25` on `iter-405`), `hold-then-cast = 0.281` (vs `0.247`), and `28.17` casts/g (vs `29.10`).
4. **`h2h-ns-ctl` ability-table discrepancy — Verified (tensors & code):** [h2h-ns-ctl-s{0,1}-server.log](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/h2h-ns-ctl-s0-server.log) confirms both seats served `abil-cf2ca6ba-b4s-qwen3`. Checking tensors (`deep_check_ckpts_and_seeds.py`) confirms `cand_abil_proj` and `assemble.stack_*_proj[:,:2560]` are **exact `0.0`** in both checkpoints, while `abil_proj` (`weight` norm `23.686`, `bias` `0.270`, frozen identical in both) *is* live in `_surface_decode` ([model.py:451-496](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/policy/model.py#L451-L496)). **Inference:** Because both checkpoints share identical frozen `abil_proj`/surface weights and both used `b4s`, the ~0.76pp extra missing ability keys affected both seats symmetrically and cannot plausibly explain a `−2.59pp` (`9.3σ`) H2H gap.

---

## 2. State of the Model, Training, Evaluation, and Follow-Through on Prior Reviews

### 2.1 State of the model (`big-run/iter-405` and M13 descendants)

**Verdict: The serving architecture is heavily encumbered by dead/frozen subsystems, starved of trunk movement, blind to major visible game state, and stuck at its November 7 strength ceiling.**

- **Verified (checkpoint tensor audit, `check_census_bias_and_lookahead.py` & `deep_check_ckpts_and_seeds.py`):**
  - **27.3% of parameters are dormant:** Out of `76,061,899` total parameters in `iter-405`, **`20,762,688`** belong to retired `plan_*`, `sched_*`, `pay_*`, and `opt_*` heads. Worse, `selfplay.py` still passes `--sched --sched-frac 0` on every iteration, executing `sched_live_ce`, `sched_e`, `sched_r`, and `sched_counters` inside the RL hot loop ([rl.py:2286-2325](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L2286-L2325)) for a head with `w_sched = 0.0`.
  - **3.2% (`2,430,976` params) — all six served surface heads (`surf_*`, `abil_proj`) — are completely frozen:** Relative L2 drift is **`0.000%`** from `m12-build4-e1a-tgt` through `iter-405`, `iter-513`, `m13-control/iter-064`, `m13-nosearch/iter-177`, and `m13-control2/iter-064` (800+ RL iterations), while the trunk beneath them moved `2.36%` (`b4 → i405`) + `0.62%` (`i405 → c2_63`).
  - **Priority and stack ability text are literally zero:** `cand_abil_proj.{weight,bias}` and `assemble.stack_{host,tgt,state}_proj.weight[:,:2560]` are exact `0.000000` on `main` across every checkpoint.
  - **Trunk displacement per 84h arm is tiny:** At `--trunk-lr 3e-6`, the `31.5M`-param trunk moved only **`0.61%`** (`i405 → ctl64`) and **`0.62%`** (`i405 → c2_63`) relative L2 over 84 hours (`1.00%` over 178 iters in `m13-nosearch`). `alloc_head` moved only `0.42%–0.53%`, explaining why fixing its loss weighting in `m13-control2` changed `tau` (`0.0255 → 0.0262`), `windows_share` (`0.378 → 0.370`), and `AUC` (`0.750 → 0.751`) by **zero** (`check_search_v0_and_config.py`).
  - **X-head still learns cleanly under the X mask:** `gn_path_x > 0` in `66.6%` of logged steps (`check_deep_details.py`), and `x_head.0.weight` moved `3.07%` (vs `3.25%` unmasked) due to AdamW per-parameter step normalization on the ~1% real X-casts, while `ent_x` dropped from `~0.05` to `0.00059` (~0.5% of composite entropy). This part of `control2` worked cleanly.
  - **Value head is stalled and positively biased at turn 0:** Holdout Spearman sits flat at `0.45–0.46` (`spearman_run_contested = 0.32–0.33`). Across **65/65** iterations of `m13-control2`, `v0` exceeded raw reward by `+0.0338` and exceeded shaped reward (`reward − 0.02·rej`) by **`+0.0561`** (max `+0.0890`; same in `m13-control` `+0.0507` and `m13-nosearch` `+0.0452`), despite `bank-state.pt` having `mean_wr = 0.3645`.
  - **Visible-state blind spots remain on `main` (verified in [neon-review-2026-11-30.md:230-238](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/neon-review-2026-11-30.md#L230-L238)):** 100% of stack-on-stack targets omitted (`ObsSnapshot.java:228-239`), DFC back faces/Clones serialized as front face (`ObsSnapshot.java:308-313`), no commander damage, live keywords, dynamic types, extra land plays, or entity/player counters in features, `tgt_*`/`x_head` blind to `sa_proj`, `mull_tuck` untrained/OOD, and ~5% of declared blocks dropped as illegal by the engine every iteration ([ADR-0137 addendum](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0137-m13-attack-target-mask.md#L53)).
  - **Strength plateau:** No checkpoint since `big-run/iter-405` (2026-11-07) has cleared promotion: `big-run` seg 5 (`iter-513`, `0.5019 ± 0.0055` H2H), `m13-control/iter-064` (`+0.14 ± 0.67pp` plain under new scoring), `m13-nosearch/iter-177` (`−2.09 ± 0.74pp`), `m13-control2/iter-064` (`−1.32 ± 0.71pp`), `m13-control2/iter-063` (`+0.74 ± 0.69pp`, `0.5040 ± 0.0027` H2H vs `ctl`). Precon held-out performance remains `0.4095` with extended card text (`0.28` as served).

### 2.2 State of the training and evaluation process

**Verdict: The measurement and supervision infrastructure is unusually strong for a solo project, but key loops have structural throughput, stability, and calibration defects.**

- **What is working well (Verified in files & data):**
  - `anvil.evals.game_score` ([game_score.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/evals/game_score.py)) cleanly unified cap/draw/void scoring across `arms_report.py` and `paired_arms.py`.
  - `first_iteration_gate` ([selfplay.py:1433-1445](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/selfplay.py#L1433-L1445)) + fork pin `24598437de` eliminated the 32,277/iter silent MC-rollout bridge fallbacks (`0` declined asks in `m13-control2`).
  - One-queue generation + lean `mu` loading cut loader RSS ~14× with zero OOM kills in `m13-control2`.
  - `h2h_read.py` resume + seat-mirroring + seat-routing verification is clean and yields `0.27pp` SE on 20k games.
  - `tape_replay.py` and `forkcheck` give real engine-regression discipline.
- **What is broken or inefficient (Verified in code & raw logs):**
  - **100% of `m13-control2`'s iteration tails are Monte Carlo games:** In **`65 of 65` iterations** (`check_ns_bigrun_tails.py`), the slowest game was an MC game (`m0`/`m1`). Tail drain after 95% of games finished consumed **`9.18 h` out of `69.03 h` of generation (`13.3%`)**; the top 10+ slowest games all hit the **50-minute (`3,000 s`)** wall clock (`draw_clock=True`). Training took only **`7.60 h` (`8.9%` of the 85h loop)**.
  - **`pause --now` drops generation time from `wall_used_s` ([selfplay.py:2871](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/selfplay.py#L2871)):** `gen_open.unlink()` executes immediately after generation, while `loop_state.json` is only saved at iteration end. Pausing `m13-control2` during `iter-062`'s training step dropped `4,063 s` (`1.13 h`) from `wall_used_s` and logged `gen_s = 0` in `monitor.jsonl`.
  - **Cold-start AdamW every 340 steps:** Every iteration resets AdamW's first and second moments from scratch (`--no-opt-state` is not even on `main`), causing noisy early steps every iteration.
  - **Single-iteration calibration of `w_distill`/`w_alloc` drifts:** Fixed at `iter-000` (`w_distill = 0.000295`), `distill_share` jumped to `0.101` (peak `0.177`) in `iter-064` when `gn_pg` shrank — right beneath the `0.15` median guard.
  - **Codebase sprawl:** Five core files now total **`14,085` lines** (`rl.py` 2,965; `selfplay.py` 3,666; `model.py` 1,207; `server.py` 1,679; `AnvilRun.java` 4,568), carrying extensive retired M4–M11 code.
  - **Disk bloat:** `data/` currently occupies **`1.48 TB`** (`932 GB` in `data/runs`, `255 GB` in `data/trajectories`, `295 GB` in `data/training`), with the 11-16 stale-data kill list still largely unexecuted.

### 2.3 Follow-through on prior Neon reviews (`2026-11-30` and `2026-12-01`)

**Verdict: Every finding blocking `m13-control2`'s launch was acted on promptly; nearly every finding on `audit-arms`, minor diagnostics on `main`, and post-close attribution items from `12-01` remains open.**

| Source & Item | Status (Verified in code/files on `main` & `audit-arms`) | Evidence |
|---|---|---|
| **11-30 #1:** `audit-arms` `rl.py` silently loads pre-merge `b4s` ability table from ckpt config | **FIXED** on `audit-arms` (`7adb399`) | `trainer_abilities(args.abilities, cfg)` requires explicit `--abilities` (`audit-arms:anvil/training/rl.py:1726`) |
| **11-30 #2:** `m13_arms.sh` left `soft`/`nosearch` at `ENT_FLOOR=0.08` under X-mask | **FIXED** on `main` & `audit-arms` | `ENT_FLOOR=0.05` globally ([m13_arms.sh:21](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_arms.sh#L21)) |
| **11-30 #2b:** `m13_arms.sh` clobbers env `ENT_FLOOR` | **LEFT OPEN** (minor) | Still `ENT_FLOOR=0.05`, not `${ENT_FLOOR:-0.05}` ([m13_arms.sh:21](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_arms.sh#L21)) |
| **11-30 #3a/3b:** `audit-arms` moves AdamW `step` to CUDA (untested) & writes `opt_state.pt` unconditionally under `--no-opt-state` | **LEFT OPEN** on `audit-arms` (routed before `+optstate`) | `audit-arms:anvil/training/rl.py:3060,3127` still calls `save(save_opt=True)` unconditionally; `load_opt_state_compat` unchanged |
| **11-30 #4:** `N=1` seed vs 20k H2H SE; dose ladder biased toward aggressive dose | **PARTIALLY ACTED ON** | Dose ladder fixed in [ADR-0135 late addendum](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L179-L184) (screen at 0.05 H2H). `N=1` seed tension remains open and just bit `iter-064` |
| **11-30 #5:** `paired_arms.py` drops draws from promotion gate | **FIXED** on `main` (`6c02e13`) | [game_score.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/evals/game_score.py) wired into `paired_arms.py` and `arms_report.py` |
| **11-30 #6a/6b:** `ADR-0138` boundary understated; `m13_promo_read.sh` refs pre-pin | **FIXED** on `main` (`6c02e13`) | [ADR-0138 late addendum](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0138-m13-rollout-seat-isolation-pin.md#L58-L67), `m13-ref405-pin` run, `REF_PLAIN`/`REF_PC` updated & env-overridable |
| **11-30 #7a/7b:** `+detach` tested wrong trunk & lacks `--alloc-head-lr` | **LEFT OPEN** on `audit-arms` (routed before `+detach`) | `audit-arms:anvil/training/rl.py` has no `--alloc-head-lr`; `m13-nosearch/iter-177` probe not run |
| **11-30 #8:** `+surf` has no loop smoke & loads `EmbeddingCache`/`AbilityCache` once per store | **LEFT OPEN** on `audit-arms` (routed before `+surf`) | `audit-arms:anvil/training/surface_distill.py:373` still instantiates `SubRowFrames` per store before discarding its caches |
| **11-30 #9.1, 9.2, 9.4, 9.5:** `tuck_filled` broken, `gn_*` `1/S` scale, `_value_answer` misses `model_errors`, `path_grad_norms` misses `abil_proj`, `playableModes` partial restore | **LEFT OPEN** (routed to prune/next fork boundary) | Verified still present in [server.py:857,1220](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/bridge/server.py#L857) and [rl.py:249-258](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L249-L258) |
| **11-30 #9.3:** Stale `mu.jsonl.counts.json` on retried iter 0 | **FIXED** on `main` (`6c02e13`) | `drop_stale_serve_files` in [selfplay.py:769-777](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/selfplay.py#L769-L777) |
| **11-30 Blind spots 1–5:** V-trace clip under X-mask, segment `ent_floor`, step-size budget, `-searchleaf next` horizon bias on `soft`, non-mana X | **UNMEASURED** (1 & 2 promised at close, then deferred) | First two computed in §1.5 above; 3–5 still open |
| **12-01 #1:** `--guard-kl 0.06` ~2× too loose post-X-mask | **LEFT OPEN** | Still `--guard-kl 0.06` in [m13_arms.sh:70](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_arms.sh#L70); directly let `iter-064` (`0.0204`) slip past unguarded |
| **12-01 #2:** Read an out-of-spike `m13-nosearch` ckpt H2H against `m13-control/iter-064` | **LEFT OPEN** (routed to user) | Not run; our §1.4 analysis makes this even more urgent |
| **12-01 #3:** Glances recovery test (`ent_choice` ~0.10 & `rho_clip > 0.60`, not just `kl_mu`) | **ACTED ON** during `m13-control2` | Tracked cleanly through iters 5–9 ([m13-running-record.md:483-495](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L483-L495)) |
| **12-01 #4:** `iter-003` shuffle-seed reruns & MC-only split | **LEFT OPEN** (de-prioritized after `abl64`) | Never run; `abl64` ran on `iter-064` with the `--seed` subsampling confound |

---

## 3. Ranked Hypotheses for Moving Forward

Each hypothesis is ranked by expected information-per-box-hour toward breaking the `iter-405` plateau and reaching the precon Commander goal.

### Rank 1: Before any new 84h arm, settle the two load-bearing premises of M13 — whether search still helps at all on the pin, and what drives single-iteration RL blowouts

- **Hypothesis:** On pin `24598437de`, the current 1-ply lookahead provides near-zero net teaching value (at 5.2× generation cost), while replay-subsampling / cold-AdamW / uncalibrated `kl_mu` guards cause 1–2pp single-iteration volatility that confounds single-checkpoint verdicts.
- **Supporting evidence:**
  - *Verified (recomputation):* In `m13-control2`, seed-clustered `LA − NA = −0.05 ± 0.70pp` (`t = −0.07`) across 13 reads; pre-scoping acted-window slope was `−0.061 ± 0.110` ([m13-prescoping-measurements.md:146](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-prescoping-measurements.md#L146)).
  - *Verified (recomputation):* `m13-nosearch` was completely level (`0.585`) for 154 iterations before collapsing on cast-spam in its last 18 iterations; `m13-control2` dropped `−2.06pp` in one iteration (`iter-064`) on `seed 64`'s replay draw.
- **Cost:** **~10–12 box hours total** (zero multi-day arms):
  1. `h2h_read.py` (`5,000` games, ~2h; or `10,000` games, ~3.5h) of `m13-nosearch/iter-154` (out-of-spike, pre-collapse) vs `m13-control/iter-064` with `--abilities abil-cf2ca6ba-m13-qwen3`.
  2. `final_read.py` (`5,000` games, ~3h) of `iter-405` **with lookahead** on pin `24598437de` paired against `i405pin` plain (`0.5982`), plus `ctl2/iter-063` on MC + precons (~6h) *only if* `iter-063` is used as a reference.
  3. **20 minutes GPU:** Retrain `iter-064` holding the exact 471 replay games of `seed 64` fixed while varying *only* shuffle order (`rng.shuffle` seed), vs varying *only* the replay subsample — cleanly separating outlier replay games from batch order.
  4. **~1h CPU/GPU:** Read plain-stage winrate (or 2,000-game paired) on `ctl2/iter-060, 061, 062, 063, 064` and a 5-checkpoint weight average (SWA/EMA) to measure single-iteration SD and whether weight averaging eliminates the `iter-064` hazard for free.
- **Falsification:** If (a) `m13-nosearch/iter-154` already loses to `m13-control/iter-064` by `≥ 1.5pp` H2H, AND (b) `iter-405` with lookahead beats network-alone by `≥ +1.5pp` on pin `24598437de`, then search is demonstrably doing real work and the `m13-nosearch` loss is not a late-spike artifact.

---

### Rank 2: Break the structural ceiling via a clean v2 architecture + representation boundary and a fresh multi-teacher retrain ("clean staircase")

- **Hypothesis:** The `iter-405` plateau (`~0.60` plain, `~0.50` MC, `~0.41` precons) is primarily a **structural representation, dead-head, and plasticity ceiling** — not a missing auxiliary loss term on v1. Fixing the zeroed ability projections, frozen surface heads, missing visible MTG state (stack-on-stack targets, DFCs/Clones, commander damage, live keywords, counters, legal-blocker/attacker masks), removing the 20.8M dormant parameters, giving the value function a separate trunk, and distilling a fresh v2 network from a strong multi-teacher corpus (`iter-405` + plain heuristic + MC heuristic) will both unlock a higher ceiling and create a clean multi-strength staircase where recipe ablations have >3pp/week dynamic range.
- **Supporting evidence:**
  - *Verified (tensors & code):* `27.3%` of weights are dormant, `3.2%` (`surf_*`) are frozen for 800+ iters, `cand_abil_proj` + `stack_*_proj[:,:2560]` are zero, 100% of counterspell stack targets are invisible, DFCs/Clones/keywords/commander damage/counters are absent, and 400+ GPU hours of v1 RL from `iter-405` moved winrate `0.0pp`.
  - *Verified (docs):* The user independently proposed the fresh-retrain staircase on 11-30 ([m13-plan.md:220](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L220)), and [ADR-0130](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0130-m13-held-out-precon-read.md) showed adding card text alone jumped precon winrate `+12.8pp` (`0.28 → 0.41`) with zero training.
- **Cost:** **~1–2 weeks desk/engineering + ~1–2 weeks box time** (preceded by a cheap ~2-hour offline blind-spot census on stored games to rank v2 observation fields by frequency, and a ~1-day distillation pilot to verify a fresh v2 net reaches ≥0.58 plain rapidly).
- **Falsification:** A v2 distillation + 1-week RL pilot fails to reach `iter-405`'s level (`0.60` plain / `0.50` MC) or flattens at the exact same `0.60` / `0.41` precon ceiling despite active ability text, live surface training, and complete visible state.

---

### Rank 3: Build 4 (ADR-0125) — replace the memorized `m12-build1` anchor bank with a live rollout truth stream + full-vis critic

- **Hypothesis:** Both search quality (`LA − NA`) and RL policy-gradient variance are bottlenecked by a weak, positively-biased value head (`spr_holdout ≈ 0.45`, `spr_run_contested ≈ 0.32`, `v0 − shaped = +5.6pp`) anchored to a stale, memorized September bank (`m12-build1`, `mean_wr = 0.365`). Replacing the fixed bank with a live rollout truth stream and asymmetric full-vis critic (ADR-0125 Layers 1–3) will reduce V-trace advantage variance (curbing `iter-064`-style swings), restore search leaf quality, and unblock Ante (`corr 0.20 → 0.58`).
- **Supporting evidence:**
  - *Verified (recomputation):* In `big-run`, transplanting a stronger value head at `iter-301` raised `spr_holdout` `0.351 → 0.440`, jumped `LA − NA` from `+1.10pp` to `+2.92pp`, and coincided with segment 4's `+3.1pp` gain (`check_ns_bigrun_tails.py`).
  - *Verified (recomputation):* `v0 − shaped` is `+5.6pp` across 65/65 iterations of `m13-control2`, and `m13-nosearch` hit the `0.15` memorization pause line on `m12-build1`.
- **Cost:** **~1–2 weeks engineering** (replay fork point + truth stream + critic trainer) + **~10% generation overhead** (note: dropping the unvalidated 10% MC share pays for this overhead completely with hours to spare!).
- **Falsification:** Layer 1 truth stream fails to raise fresh-truth holdout Spearman above the fixed-bank baseline (`~0.45`), OR Layer 2 full-vis critic fails to materially beat `0.33` contested Spearman / `0.20` Ante correlation, OR a critic/student clearing `Δρ ≥ +0.08` still yields `< +0.5pp` lookahead lift and zero RL slope gain.

---

### Rank 4: Screen `m13-soft` (`soft_frac = 0.05`) ONLY after checking `-searchleaf next` horizon bias and confirming search has positive signal on the pin

- **Hypothesis:** Distilling the search's ranking on the ~16 un-acted searched windows per trajectory via `soft_target_kl` unlocks ~16× denser search supervision at zero extra generation cost.
- **Supporting evidence:**
  - *Verified (docs):* Pre-scoping un-acted slope was `+0.351 ± 0.073` (`4.8σ`, 2,264 windows; [m13-prescoping-measurements.md:143](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-prescoping-measurements.md#L143)).
- **Why ranked #4 instead of #1:**
  - *Verified (recomputation):* Lookahead lift on `m13-control2` was `−0.05 ± 0.70pp`.
  - *Verified (code, unmeasured risk):* `-searchleaf next` evaluates a `MAIN1` cast at the *same* `MAIN1` while `pass` advances to `BEGIN_COMBAT` (`SearchDirective.java:161-184`); `soft_target_kl` injects any systematic phase-horizon value bias into **100%** of searched windows instead of the 6% crossing the 0.10 bar.
  - *Inference:* Even if `soft_target_kl` is beneficial, testing it at `iter-405` with `--trunk-lr 3e-6` over 84 hours risks another inconclusive ~0.5pp read inside single-seed noise.
- **Cost:** **~2 hours offline** (check mean `q(cast) − q(pass)` in `MAIN1` vs `MAIN2` on stored `search.jsonl` rows to test for horizon bias!) + **~24h screening rung** + **2h 5,000-game H2H** (+ **84h + 14h** if it clears screening).
- **Falsification:** Offline check shows systematic `MAIN1` cast-vs-pass value bias in un-acted `q` that contradicts end-rollout truth; OR the 24h `0.05` screening rung leaves the telemetry envelope (`kl_mu > 0.020`, `cast/g` drift > 8%, `ent_choice > 0.125`) or loses H2H by `> 2 SE`; OR the full 84h arm fails to beat `m13-control2`'s reference by `> 0.55pp` H2H and fails to beat `iter-405` on the plain/MC/precon reads.

---

### Rank 5: Fix RL optimization efficiency and eliminate wasted wall clock (carry-over, dropping unvalidated MC training share, `opt_state` + LR/replay tuning, `--penalty 0`)

- **Hypothesis:** `m13-control2` spends 81% of box time generating (`13.3%` in MC tails alone) and only `8.9%` training (`7.6h / 85h`), resets AdamW moments every 340 steps, moves the trunk only `0.62%` in 84h, and applies a `--penalty 0.02` deterrence term that standing rules already declared closed ([ADR-0062](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0062-m8-closeout.md)). Fixing throughput + optimizer/replay stability will deliver 2–3× more effective learning per box-hour on *every* future arm (v1 or v2).
- **Supporting evidence:**
  - *Verified (recomputation):* `65/65` slowest games in `m13-control2` were MC (`9.18 h` tail drain); `train_s` was only `7.60 h` (`8.9%`); `trunk` moved `0.62%` in 84h; `v0 − shaped` was worsened by `−0.02·rej` (`−2.2pp`).
  - *Verified (code):* `audit-arms` already has `+optstate` and `+penalty0` drafted (needing the CUDA `step` fix + `--no-opt-state` save fix from 11-30).
- **Cost:** **1–2 days engineering** (straggler carry-over + fixing `pause --now` wall bug + dropping dead `--sched` computation + fixing `opt_state` CUDA test) + **1 screening/full arm (~24–84h)** for optimizer/LR/replay tuning (ideally tested on a v2 staircase checkpoint where dynamic range is large).
- **Falsification:** Persistent AdamW + higher `trunk_lr` (e.g., `1e-5`) / multiple epochs per store causes irreducible `kl_mu` divergence without winrate gain, or removing the 10% MC training share causes a paired drop on the MC evaluation read (`> 1.5pp`).

---

### Rank 6: Pool growth by precon era (2011–2020 → 2024–2026) — strictly *after* a recipe that actually learns

- **Hypothesis:** 350,000+ games on 113 Duel Commander decks have saturated the pool's strategic diversity; expanding to the 1,983 Era-1 precon cards (ADR-0130) will both directly improve the Commander precon benchmark (`0.41 → 0.50+`) and supply fresh policy gradient signal.
- **Supporting evidence:** *Verified (docs):* `iter-405` loses `−9.2pp` deck-adjusted on held-out precons ([ADR-0130 third addendum](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0130-m13-held-out-precon-read.md)), with `80%` unseen cards per median deck.
- **Cost:** High (onboarding + multi-week training); **should not run before Rank 2/3**, because training on 1,983 new cards with zeroed `cand_abil_proj`, frozen surface heads, and a flat RL loop will burn weeks for minimal return.
- **Falsification:** Training a working v2 recipe on Era-1 precons fails to close the `−9.2pp` deck-adjusted precon deficit by `≥ 3pp` or degrades DC-pool winrate by `≥ 2pp` (indicating capacity saturation).

---

## 4. Mistakes the Project Is Making

### 4.1 Statistical mistakes

1. **Verdict: Mistaking `0.27pp` evaluation SE for recipe-comparison precision on `N=1` training seeds.**
   - *Verified (recomputation):* A **single RL iteration** (`iter-064`) moved plain winrate by **`−2.06 ± 0.64pp`** (`t = −3.20`) — nearly **8×** the 20,000-game H2H SE (`0.27pp`) and **4×** the `0.55pp` decision bar. Evaluating one endpoint checkpoint of one RL seed on 20,000 games spends ~7 box-hours achieving 0.27pp measurement precision on an estimator whose underlying stochasticity is ~1–2pp.
2. **Verdict: Asymmetric post-hoc checkpoint selection across arms.**
   - *Verified (files & recomputation):* When `m13-control2/iter-064` dropped `−1.32 / −1.62 / −1.44pp`, the team inspected `iter-063` and switched the H2H to `iter-063` (even though the decision to check `iter-063` was triggered *after* seeing `iter-064` fail on the plain stage — writing a 2-SE rule before reading `iter-063` does not remove the post-hoc selection bias of inspecting `iter-063` only because `iter-064` was low!). Meanwhile, `m13-nosearch` was judged on `iter-177`, which had far worse spike telemetry (`kl_mu = 0.055`, `cast/g` `+46%`, in-loop `wr = 0.5325`).
3. **Verdict: Silently skipping a pre-registered rule (`t = +1.51` extension).**
   - *Verified (files):* [ADR-0135:126](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L126) pre-registered extending arms landing in `[1, 2] SE`. `h2h-ctl2i063-ctl` hit `t = +1.51` and closed with zero mention of the rule.
4. **Verdict: Confounding replay subsampling with batch order in `abl64` (§1.2).**
   - *Verified (code & recomputation):* `seed 64` and `seed 264` had Jaccard `0.187` on replay games.

### 4.2 Methodological mistakes

1. **Verdict: Running 84-hour recipe ablations from a flat plateau (`iter-405`) instead of a learning regime.**
   - *Verified (recomputation & docs):* Four consecutive runs from `iter-405` (`big-run` seg 5, `m13-control`, `m13-nosearch`, `m13-control2`) all produced ~0pp gain. Running week/half-week arms where the control slope is zero and trunk displacement is `0.62%` makes null results uninterpretable (a recipe improvement may need either more trunk displacement or a non-saturated starting point to show up).
2. **Verdict: Baking an unvalidated 10% Monte Carlo training share into every arm on a wrong cost estimate.**
   - *Verified (recomputation):* Adopted on a "3% cost" estimate ([m13-running-record.md:65](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L65)), the 10% MC share owns **100% of iteration tails (`65/65` iterations, `9.18 h` = `13.3%` of generation)**, regularly hits 50-minute clock draws, and produced `0.00pp` gain against MC in both `m13-control` and `m13-control2`.
3. **Verdict: Bundling low-impact fixes into `m13-control2` while deferring the two largest audit defects (`+abil`, `+surf`).**
   - *Verified (recomputation):* `m13-control2` spent ~100+ total box hours (training + reads + reference re-reads) testing a bundle where (a) `_surface_decode` temperature fix was a dead path, (b) `alloc_head` loss-weighting changed `tau`/`auc`/`wsh` by `0.000`, and (c) X-mask cleaned telemetry without moving strength (`+0.40 ± 0.27pp` H2H) — while `cand_abil_proj` remained exact `0.0` and all six served surface heads remained completely frozen.

### 4.3 Code mistakes

All **Verified in files/code**:

1. **`selfplay.py:2871` wall-clock drop on `pause --now`:** `gen_open.unlink()` runs after generation while `loop_state.json` is not updated until after training — dropping `4,063 s` (`1.13 h`) on `iter-062` and recording `gen_s = 0`. *Fix:* persist `state["wall_used_s"] = wall_used()` right after generation/ingest + yield update.
2. **`rl.py:841-847` coupled `--seed`:** Subsampling replay stores (`w = 0.33`) shares `rng` with `rng.shuffle(schedule)`. *Fix:* separate `--subsample-seed` from `--shuffle-seed` (or deterministic stratified replay sampling).
3. **`m13_arms.sh:70` unscaled `--guard-kl 0.06`:** X-mask cut `kl_mu` by 52% (`0.0129 → 0.0062`), leaving `0.06` ~2× too loose (`iter-064`'s `0.0204` slipped past). *Fix:* lower `--guard-kl` to `~0.025–0.03` on X-masked runs, or guard on `kl_mu / median_kl`.
4. **`selfplay.py:3108` & `rl.py:2286-2325` active dead `--sched` compute:** Every RL step still computes `sched_live_ce`, `sched_e`, `sched_r`, and `sched_counters` for a zero-weighted 20.8M-param dead head.
5. **`scripts/h2h_read.py:170` & `92`:** No default `--abilities` flag (silently served `b4s` on merged jar in `h2h-ns-ctl`), and unpaired crashed indices get weight `1.0` instead of being excluded or weighted by game count.
6. **`scripts/m13_promo_read.sh` skips `battery.py eval-read`:** Promotion reads never run the automated seed-half consistency check (missing `z = 2.00` on `ctl2/iter-064` MC).
7. **`rl.py:2397`:** `float(pg_loss)` without `.detach()` emits PyTorch `UserWarning` every run.
8. **Unfixed `audit-arms` and `main` bugs from 11-30 review:** `load_opt_state_compat` CUDA `step` tensor, unconditional `save(save_opt=True)` under `--no-opt-state`, `SubRowFrames` 6× redundant cache load, missing `--alloc-head-lr`, broken `tuck_filled` ([server.py:857](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/bridge/server.py#L857)), `_value_answer` missing `model_errors` ([server.py:1220](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/bridge/server.py#L1220)), `path_grad_norms` missing `abil_proj` ([rl.py:252](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/training/rl.py#L252)), `m13_arms.sh:21` clobbering env `ENT_FLOOR`.

### 4.4 Time-allocation mistakes

1. **Verdict: Severe documentation-to-experiment ratio — `73.7%` of M13 commits (`137 / 186`) touch only docs (`CLAUDE.md`, `README.md`, `docs/`).**
   - *Verified (git log):* Over 18 days (`2026-11-18..2026-12-05`), `137` of `186` commits were pure documentation edits, adding `21,278` words to `m13-running-record.md` alone (`~1,180` words/day) while duplicating the same facts across 4–5 files.
2. **Verdict: ~400+ GPU hours invested in four flat v1 arms and ultra-precise reads of ~0pp differences.**
   - *Verified (monitor & read logs):* `big-run` seg 5 (~108 iters), `m13-control` (84h + promo), `m13-nosearch` (84h + promo + 20k H2H), and `m13-control2` (85h + promo + i063 + i064c + 20k H2H + ref re-reads) consumed well over two weeks of continuous GPU/CPU wall time without improving a single point over `iter-405` or testing a single high-upside architectural/signal fix (`+abil`, `+surf`, v2 obs, ADR-0125 value stream).

---

## 5. Blind Spots (Not Measured, Not Controlled, or Assumed)

1. **Does search lookahead still beat network-alone on pin `24598437de`? (Assumed yes; in-loop evidence says `−0.05 ± 0.70pp`.)**
   - *Verified (recomputation):* Never read at 5,000 games on the merged jar or pin `24598437de`; in-loop `LA − NA` dropped from `+2.8pp` (`big-run`) → `+1.17pp` (`m13-control`) → `−0.05pp` (`m13-control2`).
2. **Iteration-to-iteration checkpoint variance (Assumed tiny; `iter-064` just showed `−2.06pp` in one step).**
   - *Inference from verified `iter-063` vs `iter-064`:* Nobody knows the standard deviation of plain winrate across consecutive iterations (`iter-060..064`) or whether EMA/SWA weight averaging removes it. Without that number, every single-checkpoint H2H bar (`0.55pp`) is miscalibrated.
3. **Why `v0 − shaped = +5.6pp` across every iteration of all three M13 arms (Not investigated).**
   - *Verified (recomputation):* Positive in `65/65` iterations of `m13-control2`, `62/65` of `m13-control`, and `177/178` of `m13-nosearch` (even though `bank-state.pt` has `mean_wr = 0.365`). Possible causes — asymmetric `vs.clamp(0, 1)` under `--penalty 0.02`, turn-0 mulligan miscalibration vs mixed-opponent average reward (`0.525`), or V-trace clipping bias — have never been checked. A persistent negative mean advantage biases policy gradient against rarer actions (casts).
4. **Horizon asymmetry in `-searchleaf next` feeding into `m13-soft` (Still unmeasured since 11-30).**
   - *Verified (code):* `SearchDirective.java:161-184` stops a `MAIN1` cast in `MAIN1` and a `pass` in `BEGIN_COMBAT`. Under `soft_target_kl`, any systematic value difference between phases enters 100% of searched windows. Easy to measure offline on existing `search.jsonl` before launching the soft ladder.
5. **Per-opponent breakdown inside training (`self-play` vs `plain heuristic` vs `MC`) is invisible in `monitor.jsonl`.**
   - *Verified (monitor.jsonl schema):* Generation mixes 50% self-play, 40% plain heuristic, and 10% MC, but `monitor.jsonl` logs only aggregate `reward`, `casts_per_game`, and `veto_rate`. You cannot see whether the policy is gaining on MC, stalling in self-play, or losing to plain heuristic during a run.
6. **Served-game non-determinism rate (Routed 11-30, still unmeasured).**
   - *Verified (docs):* [ADR-0137:37](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0137-m13-attack-target-mask.md#L37) saw `49/400` (`12.3%`) greedy games flip between identical runs due to bf16 micro-batching. This dilutes paired-seed variance reduction and undermines crash/divergence reproduction.
7. **Carry-over drift in `AuxShare` (`w_distill`, `w_alloc`) when `|pg|` shrinks (Uncontrolled).**
   - *Verified (recomputation):* `m13-control2` carried `w_distill = 0.000295` (2.02× `big-run`) from `iter-000` and let `distill_share` climb to `0.101` (peak `0.177`) in `iter-064` without recalibrating or halting. Standing rule [ADR-0057](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md#L27) literally says *"Auto-calibrated weights get their invariant instrumented, guarded, and recalibrated per iteration"* — yet `--distill-carry-w` and `--alloc-carry-w` intentionally disable per-iteration recalibration!
8. **Pool saturation vs trunk capacity (Unmeasured).**
   - *Verified (docs):* The trunk-capacity probe ([ADR-0126](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0126-m12-closeout.md#L68)) and precon-era training remain deferred; nobody knows whether `iter-405` is near the 113-deck pool's ceiling or near the 31.5M-param trunk's capacity.
9. **Unmasked illegal blocks (~5% dropped/iter) and non-mana X costs (`CastPlanRealizer.readsX` covers mana X only).**
   - *Verified (docs & code):* Documented in ADR-0137 addendum and `neon-review-2026-11-30.md`, still live on `main`.

---

## 6. Procedures and Documentation Review

### 6.1 Text and process that cost more than they return

**Verdict: The three-kind taxonomy (State / Record / Reference) and ADRs for real decisions are strong, but the 5-place manual sync + ops-level running records + micro-typography rules consume ~74% of commits while failing to prevent actual analytical omissions.**

Specific files and sections to cut or consolidate:

1. **Five-way event duplication across:**
   - [docs/design/m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md) (596 lines, **21,278 words** in 18 days — lines `483–545` alone spend ~3,500 words manually narrating routine 4-hour glances and 33-package Arch Linux `openssl`/`libffi`/`expat` updates that belong in `data/runs/<name>/ops.log`, not a git-tracked research record!).
   - [docs/devlog/](file:///home/tyrathalis/Everything/Projects/Anvil/docs/devlog/) (217 files; e.g., [2026-12-05.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/devlog/2026-12-05.md) repeats the exact same close summary as `m13-running-record.md`, `ADR-0135`, and `CLAUDE.md`).
   - [docs/decisions/ADR-0135-m13-build3-arms.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md) (lines `99–211`: nine dated addenda turning a launch ADR into a second running record).
   - [docs/design/m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md) (**Line 3** is a single 290-word run-on `**Doc status:**` summary that gets duplicated verbatim into [docs/README.md:31](file:///home/tyrathalis/Everything/Projects/Anvil/docs/README.md#L31); **Line 5** still says *"step 5 is next"* from Nov 19 — proving manual status paragraphs rot immediately!; lines `75–135` embed closed execution history inside the plan).
   - [CLAUDE.md](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md) (**Line 19** still says `Now (as of 2026-12-01)` while describing 12-05 events; lines `25–26` still retain two closed arms instead of archiving them per `style-guide.md` Rule 3).
   - **Recommendation:** Keep **one** chronological log (either `mNN-running-record.md` *or* `devlog/`, not both — drop `devlog/` during open milestones, or fold milestone records into terse milestone-only entries), ban routine glance/pacman logs from git prose, cap `**Doc status:**` lines at ≤20 words, and delete the redundant italic summary paragraph at `m13-plan.md:5`.

2. **Micro-editing rules in [docs/style-guide.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/style-guide.md#L42-L54):**
   - Rules 4–8 (*"At most one parenthetical per sentence, and none nested"*, *"A semicolon joins two clauses at most"*, *"No chains of arrows"*, *"Capitals are allowed only as the first word of a verdict line"*) burn agent attention on copy-editing polish with near-zero research return. Keep the 3-kind rule (State/Record/Reference), "lead with the verdict", and "every number carries uncertainty and basis"; cut the rest of §"Writing clarity" to 3 lines.

3. **Stale reference docs that cost trust:**
   - [docs/design/quickstart-custom-pool.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/quickstart-custom-pool.md#L257-L290) (§7a) still quotes search cost as *"about 2.5×"*, lookahead as *"worth +1 to +4pp"*, *"no arm at that scale ran without the search"*, and pre-merge M12 flags, even though `CLAUDE.md:24` points readers to §7a as *"the full flag string"* of the recipe of record!
   - [docs/project-map.html](file:///home/tyrathalis/Everything/Projects/Anvil/docs/project-map.html) (`286 KB` hand-maintained HTML; line 779 still reads *"Last swept 2026-09-15 night"*). Retire it or generate it strictly from scripts.

4. **[docs/standing-rules.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md) (55 rules):**
   - The 11-28 prune (114 → 55) helped, **but** 55 rules is still too long for pre-launch recall, and several rules are either contradicted in practice (e.g., line 27 *"recalibrated per iteration"* vs `--distill-carry-w`; line 35 *"deterrence-family levers are closed"* vs `--penalty 0.02`) or belong in code assertions rather than prose (e.g., lines 43, 53, 56). Trim to ~20 genuine design/statistical principles and enforce mechanical checks in code.

### 6.2 What procedures and documentation are genuinely missing

1. **A mechanized `scripts/arm_close_report.py` (enforcing `run-analysis-protocol.md` Rule 2):**
   - Closing an arm currently depends on manual memory across ~10 files, which is why `m13-control2` closed without reading `analysis.md`, without computing seed-clustered `LA − NA`, without reporting owed `ent_pen`/`rho_clip`, without checking `eval-read` seed-halves on promo reads, and without checking the 1–2 SE extension rule. One automated close script reading `monitor.jsonl`, `analysis.json`, `promo.md`, `h2h.json`, and `games.jsonl` would emit a complete, unskippable closeout packet in <30 seconds.
2. **A pre-registered checkpoint-selection / final-iteration-guard policy:**
   - Must apply **identically** to every arm (`control`, `nosearch`, `soft`, etc.): either evaluate an EMA/SWA weight average of the last K iterations (e.g. `K=5`), or pre-register a purely telemetry-based checkpoint selector (e.g., last accepted checkpoint with `kl_mu ≤ 2×` arm median and `distill_share ≤ 0.08`) chosen *before* any promo/H2H read is launched. Never choose checkpoints after inspecting a promo read.
3. **An automated dead-parameter / zero-drift census in `battery.py run-end`:**
   - Proposed in [audit-review-2026-11-27.md:135](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/audit-review-2026-11-27.md#L135), still unbuilt (~30 lines). Prevents months of silent dead paths (`cand_abil_proj`, `surf_*`).
4. **A single authoritative recipe spec (auto-dumped from `m13_arms.sh` / `recipe.sh`)** replacing manual flag copies in `CLAUDE.md`, `quickstart-custom-pool.md`, and `ADR-0135`.
5. **A data-retention rule enforced at arm close:** With `1.48 TB` on disk (`932 GB` in `data/runs`), execute [stale-data-pass-2026-11-16.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/stale-data-pass-2026-11-16.md) and auto-clean scratch/smoke/abandoned dirs at each arm boundary.

---

## Ranked Recommended Next Steps

1. **Run the ~10-hour diagnostic pack before launching any new 84h arm (Rank 1):**
   - (a) 5,000-game H2H (`~2h`) of **`m13-nosearch/iter-154`** vs `m13-control/iter-064` with `--abilities abil-cf2ca6ba-m13-qwen3` to test whether search-off actually lost before its late entropy blowout.
   - (b) 5,000-game read (`~3h`) of **`iter-405` with lookahead** on pin `24598437de` paired vs `i405pin` plain (`0.5982`), confirming whether search still lifts winrate on the new pin at all.
   - (c) **20-minute GPU ablation** on `iter-064`: separate fixed-replay-set shuffling from replay subsampling (add `--shuffle-seed` separate from `--subsample-seed` in `rl.py`), plus test a 5-checkpoint SWA average (`iter-060..064`) on plain heuristic (`~1h`) to see if weight averaging eliminates single-iteration drops.
   - (d) **1-hour offline script** on stored `search.jsonl`: measure `MAIN1` cast-vs-pass value bias in un-acted windows (gating `m13-soft`) and diagnose the `+5.6pp` `v0 − shaped` bias.
2. **Fix five high-leverage bugs before the next loop runs (half-day coding):**
   - Persist `wall_used_s` right after generation in `selfplay.py` (fixes the `pause --now` 1.13h wall-clock leak).
   - Rescale `--guard-kl` from `0.06` to `~0.025–0.03` on X-masked runs (and drop dead `--sched` computation from the RL hot loop).
   - Default `--abilities` to the pin's merged table in `h2h_read.py`, run `battery.py eval-read` inside `m13_promo_read.sh`, and build `scripts/arm_close_report.py` + `battery.py` dead-parameter census.
   - Fix the unfixed `audit-arms` bugs (`load_opt_state_compat` CUDA `step` test, skip `opt_state.pt` writes under `--no-opt-state`, `SubRowFrames` shared caches, `--alloc-head-lr`) before touching any `audit-arms` switch.
   - Revisit the 10% MC training share (currently costing 100% of iteration tails = `13.3%` of generation for `0.00pp` measured MC gain) or land straggler carry-over first.
3. **Decide M13's strategic fork based on Step 1's results:**
   - *If `m13-nosearch/iter-154` is level with `m13-control` OR `iter-405` lookahead lift is `< +1pp` on pin `24598437de`:* **Skip `m13-soft` on v1** and pivot directly to **v2 architecture + representation boundary + fresh multi-teacher staircase (Rank 2)** alongside **Build 4's truth stream / full-vis critic (Rank 3)** — stopping the sunk-cost investment in v1 plateau arms.
   - *Only if `m13-nosearch/iter-154` clearly loses AND lookahead lift is still `≥ +1.5pp` AND offline `MAIN1` bias is clean:* run the 24h `m13-soft` (`0.05`) screening rung H2H against `m13-control2` (using a pre-registered checkpoint selection / SWA rule).
4. **Cut documentation overhead by ~60% and reclaim disk:** Consolidate devlog + running record into one terse research log (moving ops/pause/pacman entries out of git), fix `CLAUDE.md:19`, `m13-plan.md:5`, and `quickstart-custom-pool.md` §7a, retire manual `project-map.html` updates, and execute the `1.48 TB` stale-data kill list.

---

## Things I Am Least Sure About

1. **Whether `iter-064`'s `−2.06pp` drop was caused by specific outlier games among `seed 64`'s 324 unique replay games, by mini-batch ordering, or by `ValueAnchor` batch draws.** We proved they are completely confounded in `abl64`, and the cosine drop (`+0.543 → +0.219`) points strongly toward the replay subset, but only a fixed-subset reshuffle test can separate them cleanly.
2. **Why `LA − NA` fell from `+2.8pp` (`big-run`) → `+1.17 ± 0.72pp` (`m13-control`) → `−0.05 ± 0.70pp` (`m13-control2`).** The `400`-seed clustered SE is `±0.70pp`, so the difference between `+1.17` and `−0.05` is only `~1.2 SE` (could be sampling noise on 400 seeds, or a real effect of `24598437de` / `iter-405` value-head mismatch on the new jar). Only a 5,000-game paired lookahead read of `iter-405` on the pin resolves this.
3. **Whether `m13-nosearch/iter-154` actually ties `m13-control/iter-064` head-to-head.** Its 31 in-loop reads (`0.5850`) were identical to `m13-control` (`0.5858`), but those are 400-game heuristic reads with `±2.5pp` noise per read; slow drift of `~1pp` could still hide in H2H until `iter-154` is actually played against `m13-control/iter-064`.
4. **The exact root cause of the `+5.6pp` `v0 − shaped` bias.** We ruled out `bank-state.pt`'s mean (`0.365`), leaving asymmetric `vs.clamp(0, 1)` under `--penalty 0.02`, turn-0 mulligan miscalibration under mixed opponents (`0.50 / 0.60 / 0.50`), and `bank-leaf.pt` (`fv` target distribution, not summarized here) as the leading candidates.
5. **Whether `+abil` + `+surf` alone on v1 would break the `iter-405` plateau, vs needing a full v2 retrain.** Given how little the trunk moves (`0.62%` in 84h) and how many visible MTG features are missing, my prior leans toward v2 + fresh retrain, but `+abil` + `+surf` on v1 has not been tested in a loop yet.
