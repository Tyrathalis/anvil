# Neon review, 2026-12-08 (23:05): the three diagnostic arms of the critic trainer

**Doc status:** record · an independent review by Gemini 4 Neon (through `agy`, with command access under the user's go-ahead of 12-08 for this review; read-only, 8 GB and 4 threads, no GPU), with the launching session's check of its findings on top. Neon's report follows unedited below the rule. It read the trainer at commit `97a6c1b`, before the loader's speed-up (`fe44dbf`).

## What was checked here

Neon ran from 22:34 to 23:05 (31 minutes, by the launch and exit times) while this session edited the loader. `git status` was clean of anything of Neon's afterwards.

| # | Neon's finding | Checked here |
|---|---|---|
| 1 | The record's bank figures reproduce on CPU to 0.0015 | Not rerun; Neon's own recomputation is the check |
| 2 | At 2% of windows a pass over the 140,304 games is about 4,840 steps, so `decorr` and `both` saw every game and entered a second pass, while `lr1e5` saw about 35,000 games | Read in `decorr`'s `metrics.jsonl`: the buffers drain at steps 4,200 to 4,800 (27 s a 200 steps, window counts falling) and refill at 5,000 (415 s). This session's record did not say so, and its earlier "19 passes" was for 3 windows a game, not 2% |
| 3 | `decorr` over `both` is not resolved: +0.0147 ± 0.0117 on the contested rows, paired | Recomputed from Neon's saved scores with this project's `midrank_spearman` and a bootstrap over games: +0.0147 ± 0.0117 contested, +0.0070 ± 0.0036 holdout. Also `decorr` over `lr1e5` +0.0364 ± 0.0166 and `both` over `lr1e5` +0.0217 ± 0.0112 contested. The scores themselves are Neon's |
| 4 | `decorr` at 5e-5 already fits games in its buffers in the second pass (−0.0235 ± 0.0101 against `both` on untrained windows of buffered games; the paired training-loss gap triples) | Not recomputed. One worker's stream, about 60 games a slice, z of 2.3 |
| 5 | The masked read rises too: +0.033 ± 0.019 (`both`) and +0.026 ± 0.024 (`decorr`) over `iter-405` on contested rows with the opponent's hand hidden, where `m13-critic` reads −0.035 ± 0.026 | Recomputed from Neon's saved scores: +0.0331 ± 0.0190, +0.0263 ± 0.0239, −0.0350 ± 0.0261 |
| 6 | The trainable value path is 39,973,018 parameters, not 44.4 million | Confirmed in `config.json` (`trainable_params`). The 44.4 million in the 18:57 entry and the diagnosis table counted the frozen text and feature tables |
| 7 | The Now bullet's "place the cause in the sampling" drops that the lower rate alone also removed the collapse | Agreed; the bullet is rewritten |
| 8 | A 40,000-step run at `decorr`'s flags is 8.3 passes at a high rate, with a buffer refill and up to twelve small tail batches at each pass's end | Arithmetic agrees. The refill is 44 seconds since `fe44dbf`, not 5.5 minutes; the tail batches are real (`drop_last` is off) |
| 9 | The full run: 3% of windows (or 2% with a fast loader), a 16,384 buffer, 2.5e-5 with cosine decay to zero over 15,000 to 20,000 steps, 2,000 validation games at 6%, evals every 1,000 steps | Judgment; taken for the full run's definition, in the 2% form, since the loader is now fast |
| 10 | Keep all four bars; add a calibration gate and a self-play floor | The bars stay as registered. The two additions are reported beside them, not gating: a change to a gate is the user's |
| 11 | A fixed count of windows a game would not speed the loader, since 97% of its time is decoding the frame | True of the loader Neon read. `fe44dbf` cuts the decode itself (observations parsed only for kept windows): 6.1 steps a second against 1.47 |
| 12 | The stack-row gap is 0.69 to 0.92 logits on every checkpoint, `iter-405` included; `ValueEvaluator.example` omits the stack fields | Not recomputed. It stands in front of the Ante read |
| 13 | The winner's-curse correction over three correlated arms is 0.002 to 0.008 | Not recomputed |

**What this changes in this session's reading.** "With the sampling fixed, 5e-5 does no damage and learns more than 1e-5" is withdrawn: `decorr` had five times the summed learning rate of `both` at step 6,000 and is not ahead of it by more than noise, and it shows early fitting in its second pass. What stands: the collapse needs both the bunched sampling and the high rate; the 2% sampling beats the 10% sampling at the same rate (+0.022 ± 0.011 contested, +0.009 ± 0.003 holdout, though the two also differ fourfold in games seen); and both 2% arms gain on the masked read as well.

---

# Independent Review: Three Short Diagnostic Arms of the Critic Trainer (`m13-critic-diag`)

## Verdict

The diagnostic arms cleanly confirm the headline diagnosis—`m13-critic`'s collapse required both bunched sampling (`keep=0.10, buffer=4096`) and the high learning rate (`5e-5`), and every arm's bank figures in the 22:13 record reproduce on CPU to `≤ 0.0013` **[ran]**—**but the session is over-reading the winner (`decorr`, `keep=0.02, buffer=16384, lr=5e-5`) and missed a structural confound that makes running `decorr`'s flags for 40,000 steps hazardous** **[ran + judgment]**. At `keep=0.02`, one full epoch of all `140,304` training games is only `~4,840` steps (`~1.21M` outcome windows), whereas at `keep=0.10` one epoch is `~24,200` steps: `decorr` and `both` therefore saw **4× more unique games (`140k` vs `35k`)** than `lr1e5` and crossed into Epoch 2 at step `~4,840`, while `decorr` integrated **5× more learning rate** (`∑LR = 0.272` vs `0.054`) than `both` **[ran]**. Directly pairing the arms on `run-holdout-seg4-fv` (`boot=5000` over games) shows `decorr` over `both` is **not resolved on contested rows** (`+0.0147 ± 0.0117`, `z = +1.25`; identical on heuristic rows `+0.0014 ± 0.0160`; dead tied on `val_600` at `0.3901` vs `0.3905`) **[ran]**, and a CPU stream X-ray catches `decorr` **already starting mild active-buffer/Epoch-2 fitting** (`decorr − both = −0.0235 ± 0.0101`, `z = −2.32`, on unkept windows of active Epoch-2 buffer games; paired Epoch-2 train loss `−0.0127 ± 0.0041`, `z = −3.10`, triple Epoch 1's gap) with `4.63%` trunk L2 drift at step 6,000 **[ran]**. Extending `decorr` to 40,000 steps would push `lr=5e-5` across **`~8.3` epochs** (risking persistent multi-epoch memorization, ~12–15% trunk drift, 8 five-minute buffer-refill stalls, and ~96 tiny partial tail batches from `drop_last=False`) in ~8 hours of 97%-decode-bound CPU work **[ran + judgment]**. The full registered run should instead run **20,000 steps (~2.75 epochs)** on the same 1,540 M13 stores at **`--keep 0.03 --shuffle-buffer 16384 --lr 2.5e-5 --warmup 1000`** (cosine decay over 20,000 steps so LR falls below `1.25e-5` as Epoch 2 opens, `~2.7h` as-is), keep all four ADR-0125 bars intact (adding only a calibration/overconfidence guard and mirror sanity check), and remember that `fixed_k` windows/game on-the-fly will not cure the loader's 97% zstd+JSON decode bottleneck—only higher `keep` or a pre-extracted value-path shard will **[ran + judgment]**.

---

## 1. Are the Figures Right?

### 1.1 Recomputed Bank Paired Reads (`scripts/critic_read.py` protocol on CPU `bf16`)

I recomputed forward passes on CPU (`CUDA_VISIBLE_DEVICES=`, 4 threads, `torch.autocast("cpu", bfloat16)`, commit `97a6c1b` copies of `dataset.py`/`critic_data.py`/`finetune_value.py`) for `big-run/iter-405/train/last.pt`, `m13-critic/best.pt` (step 40k), and all three diagnostic arms' `last.pt` (step 6k) **and** `best.pt` (step 4k for `decorr` and `both`; step 6k for `lr1e5`) on both [run-holdout-seg4-fv](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/run-holdout-seg4-fv/bank-state.pt) (FV) and [run-holdout-seg4](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/run-holdout-seg4/bank-state.pt) (MK) **[ran]**. All SEs below use `critic_read.py`'s game-cluster bootstrap (`boot=1000, seed=0`; re-checked at `boot=5000`, shifting SEs by `≤ 0.0007`) **[ran]**.

| Checkpoint (FV) vs `iter-405` (MK) | Split (`n` rows / `G` games) | Record / `critic-read.jsonl` (GPU) **[read]** | Recomputed (CPU `bf16`) **[ran]** | Recomputed Margin ± SE (`z`) **[ran]** |
|---|---|---:|---:|---:|
| `decorr/last.pt` (6k) | holdout (`1,894` / `500`) | `0.8114` (`+0.0330 ± 0.0079`) | `0.8115 ± 0.0125` | `+0.0328 ± 0.0079` (`+4.16`) |
| `decorr/last.pt` (6k) | contested (`698` / `331`) | `0.4143` (`+0.0934 ± 0.0256`) | `0.4145 ± 0.0387` | `+0.0926 ± 0.0256` (`+3.62`) |
| `decorr/last.pt` (6k) | holdout-mirror (`941` / `250`) | `0.8117` (`+0.0410 ± 0.0113`) | `0.8115 ± 0.0173` | `+0.0405 ± 0.0113` (`+3.58`) |
| `decorr/last.pt` (6k) | contested-mirror (`369` / `175`) | `0.4153` (`+0.1077 ± 0.0385`) | `0.4155 ± 0.0502` | `+0.1074 ± 0.0386` (`+2.78`) |
| `decorr/last.pt` (6k) | contested-heur (`329` / `156`) | *(not printed)* | `0.4144 ± 0.0542` | `+0.0769 ± 0.0335` (`+2.30`) |
| **`decorr/best.pt` (4k)** | **holdout / contested** | *(not in `critic-read.jsonl`)* | `0.8038` / `0.4093` | **`+0.0252 ± 0.0075` / `+0.0875 ± 0.0241`** |
| `lr1e5/last.pt` (6k) | holdout (`1,894` / `500`) | `0.7954` (`+0.0169 ± 0.0060`) | `0.7953 ± 0.0136` | `+0.0167 ± 0.0060` (`+2.77`) |
| `lr1e5/last.pt` (6k) | contested (`698` / `331`) | `0.3772` (`+0.0564 ± 0.0201`) | `0.3781 ± 0.0391` | `+0.0563 ± 0.0201` (`+2.80`) |
| `lr1e5/last.pt` (6k) | contested-mirror (`369` / `175`) | `0.3759` (`+0.0682 ± 0.0307`) | `0.3764 ± 0.0508` | `+0.0683 ± 0.0308` (`+2.22`) |
| `lr1e5/last.pt` (6k) | contested-heur (`329` / `156`) | *(not printed)* | `0.3839 ± 0.0550` | `+0.0464 ± 0.0268` (`+1.73`) |
| `both/last.pt` (6k) | holdout (`1,894` / `500`) | `0.8045` (`+0.0261 ± 0.0060`) | `0.8045 ± 0.0129` | `+0.0258 ± 0.0060` (`+4.33`) |
| `both/last.pt` (6k) | contested (`698` / `331`) | `0.4001` (`+0.0792 ± 0.0203`) | `0.3997 ± 0.0372` | `+0.0779 ± 0.0203` (`+3.83`) |
| `both/last.pt` (6k) | contested-mirror (`369` / `175`) | `0.3893` (`+0.0817 ± 0.0299`) | `0.3895 ± 0.0484` | `+0.0814 ± 0.0300` (`+2.71`) |
| `both/last.pt` (6k) | contested-heur (`329` / `156`) | *(not printed)* | `0.4129 ± 0.0522` | `+0.0755 ± 0.0288` (`+2.62`) |
| **`both/best.pt` (4k)** | **holdout / contested** | *(not in `critic-read.jsonl`)* | `0.8019` / `0.3905` | **`+0.0232 ± 0.0054` / `+0.0686 ± 0.0176`** |
| `m13-critic/best.pt` (40k) | holdout / contested / cont-mirror | `0.7957` / `0.3759` / `0.3384` | `0.7955` / `0.3771` / `0.3404` | `+0.0168 ± 0.0081` / `+0.0553 ± 0.0284` / `+0.0323 ± 0.0419` |

*(Reference `iter-405` MK recomputes to `0.7786 ± 0.0148` holdout, `0.3218 ± 0.0390` contested, `0.7709 ± 0.0209` holdout-mirror, `0.3081 ± 0.0524` contested-mirror, `0.7644 ± 0.0234` holdout-heur, `0.3375 ± 0.0564` contested-heur vs GPU `0.7784 / 0.3209 / 0.7707 / 0.3076` **[ran + read]**. Every discrepancy is `≤ 0.0015` from CPU-vs-GPU `bf16` rounding; at `boot=5000`, key contested margin SEs are `0.0257` (`decorr`), `0.0201` (`lr1e5`), `0.0207` (`both`) **[ran]**.)*

### 1.2 Other Figures Recomputed in the 18:57–22:13 Entries (and What Is Imprecise or Wrong)

1. **`metrics.jsonl` validation table & run logs — VERIFIED `[ran + read]`:** Every validation BCE, AUC, window count (`1,496,849`, `1,500,935`, `1,496,849`), and wall time (`71.2`, `22.3`, `68.1` min) in [m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L913-L935) matches the four `metrics.jsonl` files and [run.log](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-diag/run.log) to the printed digit.
2. **Omitted uncertainty on `val_600` (`50,572` windows, `600` games) `[ran]`:** The 22:13 table prints `val_bce` to 4 decimals with no SE. On a 150-game subset (`val_600[::4]`, `2,410` windows), paired game-cluster bootstrap SE (`boot=2000`) is `±0.0113–0.0143` vs `iter-405` and `±0.0054–0.0089` between arms (`decorr_6k − both_6k = −0.0090 ± 0.0054`; `decorr_6k − decorr_4k = −0.0107 ± 0.0064`), which scales by `1/√4` to **`~±0.006–0.007` vs `iter-405` and `~±0.0027–0.0032` between arms on all 600 games** **[ran + judgment]**. Consequently, `decorr` (`0.3901`) vs `both` (`0.3905`) on `val_600` (`−0.0004`, `< 0.2 SE`) and `decorr` step 4k (`0.3879`) vs 6k (`0.3901`, `+0.0022`, `< 0.8 SE`) are both inside `val_600` game-sampling noise.
3. **Omitted `best.pt` vs `last.pt` distinction `[ran + read]`:** In both `decorr` and `both`, `best.pt` is **step 4,000** (`0.3879` and `0.39050`), not step 6,000 (`0.3901` and `0.39053`). Reading `last.pt` is right for an equal-step diagnostic, but the record omits that `best.pt` stopped updating after step 4,000 in both `keep=0.02` arms (right before Epoch 1 ended).
4. **Speed and buffer-fill arithmetic (line 933) — PARTIALLY IMPRECISE `[ran]`:**
   - The record writes *"Filling the 16,384-window buffers took about six minutes... about 350 a second, the loaders decoding about 42 games a second... A 40,000-step run at 2% is about eight hours"*.
   - Recomputed from [decorr/metrics.jsonl](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-critic-diag-decorr/metrics.jsonl) and [both/metrics.jsonl](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/m13-critic-diag-both/metrics.jsonl): the `~5.3 min` (`317s`) buffer fill happened **twice**—once at step 0 (`wall_s[200] = 446.8s` vs steady `~130s/200 steps`) and **again at steps 4,800–5,000 (`Δwall = 414.8s`) when Epoch 1 ended and Epoch 2 began**! Between steps 4,200 and 4,800 (buffer drain, zero decoding), GPU throughput hit **`~1,818 win/s`** (`27.5s/200 steps`). Steady-state decoding throughput (steps 200–4,000 and 5,000–6,000) was **`~385 win/s` (`~44.5 games/s`; `~46 games/s` including the ~209k buffered+prefetched windows decoded but unyielded at step 6k)**, slightly above the record's `42 games/s`. The 40k-step projection (`~7.7–7.9h`, ~8h) is right, **and includes `~45–48 min` of pure Epoch-boundary buffer-refill stalls** (`8 × ~5.5 min`).
5. **Factual error carried from 18:57 (line 903 & [diagnosis check table](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/neon-critic-diagnosis-2026-12-08.md#L14)): "44.4 million trainable parameters" `[ran]`:** `iter-405`'s `state_dict` has `44,370,103` elements under `VALUE_PATH`, **including `4,397,085` frozen embedding buffers** (`cards.text` `4,354,560` + `cards.feats` `42,525`). True `requires_grad=True` parameters are **`39,973,018`** (exact `config.json["value_finetune"]["trainable_params"]`), of which **`37,779,962`** moved (`2,193,056` are dormant `assemble` ability/sched projection columns).
6. **`CLAUDE.md` `Now` bullet (`97a6c1b`, [CLAUDE.md](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md#L26)) over-compresses the 22:13 reading `[read]`:** It states *"Three 6,000-step arms place the cause in the sampling"*, dropping the record's own finding that `lr1e5` kept the exact bunched sampling (`keep=0.10, buf=4096`) and still removed the collapse.

---

## 2. Is the Reading Supported? Alternative Explanations & Hidden Confounds

**What stands:** The first half of the 22:13 reading—that `m13-critic`'s catastrophic collapse required **both** bunched sampling (`keep=0.10, buf=4096`) and `lr=5e-5`, and removing either eliminates collapse through step 6,000—is solidly supported (`val_bce` drops to `0.390–0.393` vs `m13-critic`'s `0.4898`) **[ran + read]**.

**What is NOT supported:** Both halves of *"with the sampling fixed, 5e-5 does no damage through 6,000 steps and learns more than 1e-5 does"* are confounded or partially contradicted by direct CPU diagnostics **[ran + judgment]**. Below are **five distinct alternative explanations / hidden differences** between the arms, ranked by impact, with what separates each.

### 2.1 Hidden Confound #1: `keep=0.02` vs `keep=0.10` Changed Unique-Game Exposure by 4× and Crossed Into Epoch 2 `[ran]`

The arms' names (`decorr`, `lr1e5`, `both`) describe decorrelation and LR, **but changing `--keep` 5× at fixed `--steps 6000` also changed epoch length 5×**:
- Across `140,304` train games (`~431` outcome windows/game at `keep=1.0`, `~60.5M` total outcome windows **[ran]**):
  - At `keep=0.10` (`m13-critic`, `lr1e5`): 1 epoch = **`~6.05M` outcome windows (`~24,200` steps)**. By step 6,000 (`1,500,935` outcome windows), `lr1e5` saw only **`~24.8%` of Epoch 1 (`~34,800` unique games)**, stepping ~43 times per game!
  - At `keep=0.02` (`decorr`, `both`): 1 epoch = **`~1.21M` outcome windows (`~4,840` steps)**—confirmed to `< 0.5%` in `decorr`/`both`'s `metrics.jsonl` by the step `4,200–4,800` buffer drain (`wall_d` dropping `130s → 27s`), partial tail batches (`d_win` dropping `49,980 → 49,316 → 48,452`), and the step `4,800–5,000` Epoch-2 refill (`wall_d = 414.8s`) **[ran]**. By step 6,000 (`1,496,849` outcome windows), `decorr` and `both` saw **all `140,304` unique games (`1.24` epochs)**—**4.0× more independent 1-bit game outcomes** than `lr1e5`!
- **Why this matters:** `both` beating `lr1e5` at the same `lr=1e-5` (`+0.0091 ± 0.0031` holdout `z=+3.00`, `+0.0217 ± 0.0113` contested `z=+1.91`) is a mixture of **(a) 4× more unique binary outcomes** AND **(b) less in-buffer game chasing** (our X-ray proves `lr1e5` still has a residual active-buffer trough and 15.7% more trunk drift than `both`—see §2.4).
- **What separates them:** Comparing `both` (`keep=0.02, buf=16384, lr=1e-5`) restricted to `--max-games 35000` against `lr1e5` at step 6,000 (matching unique games), or comparing `lr1e5` at step 24,200 (1.0 epoch) against `both` at step 4,840 (1.0 epoch).

### 2.2 Alternative Explanation #2: `decorr` (`5e-5`) Simply Integrated 5× More LR Distance Than `both` (`1e-5`) at Step 6,000—Not Higher Asymptotic Learning `[ran + judgment]`

- Because `--schedule-steps 40000` held LR nearly constant after warmup (`4.80e-5` vs `0.96e-5` at step 6k), `decorr` integrated **`∑LR = 0.2717`** (`4.63%` trunk L2 drift) while `both` integrated only **`∑LR = 0.0543`** (`1.37%` trunk L2 drift)—a **5.0× optimization-horizon gap** **[ran]**.
- **Trajectory evidence strongly favors "optimization-speed gap, not higher ceiling":**
  - `both` (`1e-5`) is still climbing monotonically at step 6,000 (`0.3546 → 0.3794 → 0.3888 → 0.3900 → 0.3945 → 0.3999` contested; `0.3963 → 0.3947 → 0.3939 → 0.3905 → 0.3931 → 0.3905` val BCE) **[read]**.
  - `decorr` (`5e-5`) jumped quickly by step 2k–3k and then flattened/oscillated (`0.4086 → 0.4164 → 0.4084 → 0.4023 → 0.4142` contested; `0.3962 → 0.3944 → 0.3879 → 0.3938 → 0.3901` val BCE) **[read]**.
  - At **matched `∑LR`** (`both` at step 6k `∑LR=0.054` vs `decorr` at step 1k–2k `∑LR=0.025–0.075`), `both` achieves **better `val_bce` (`0.3905` vs `0.3962`)** and comparable bank Spearman (`0.8045 / 0.400` vs `0.799–0.807 / 0.379–0.409`) **[ran + read]**.
  - Both arms' trunk weight deltas point in nearly the same direction (`cos(decorr_4k, both_4k) = +0.781`, `cos(decorr_6k, both_6k) = +0.754`, vs only `0.11–0.19` against `m13-critic/best.pt`) **[ran]**.
  - **FV vs MK decomposition (`boot=2000`, CPU `bf16`) `[ran]`:** Every clean arm gains on **both** visible board (`MK − ref`) and opponent hand (`FV − MK`), and `decorr`'s entire numerical edge over `both` is simply further progress along the `FV − MK` ramp (which scales monotonically with weight drift), while its masked reading has already stopped rising:

| Model (trunk L2 drift) | Holdout `FV` / `MK` (`FV−MK` ± SE) | Contested `FV` / `MK` (`FV−MK` ± SE) | Contested `MK − ref` ± SE | Contested-Mirror `FV−MK` ± SE | `rms\|fv−mk\|` (holdout logits) |
|---|---|---|---|---|---:|
| `ref405` (`0.00%`) | `0.7778` / `0.7786` (`−0.0008 ± 0.0023`) | `0.3216` / `0.3218` (`−0.0002 ± 0.0082`) | `0.0000` | `−0.0007 ± 0.0103` | `0.235` |
| `both_4k` (`1.04%`) | `0.8019` / `0.7923` (`+0.0095 ± 0.0030`) | `0.3905` / `0.3605` (`+0.0300 ± 0.0133`) | `+0.0387 ± 0.0156` | `+0.0335 ± 0.0173` | `0.331` |
| `both_6k` (`1.37%`) | `0.8045` / `0.7899` (`+0.0145 ± 0.0035`) | `0.3997` / `0.3549` (`+0.0448 ± 0.0151`) | `+0.0331 ± 0.0187` | `+0.0526 ± 0.0209` | `0.431` |
| `lr1e5_6k` (`1.59%`) | `0.7953` / `0.7800` (`+0.0153 ± 0.0039`) | `0.3781` / `0.3334` (`+0.0446 ± 0.0154`) | `+0.0116 ± 0.0176` | `+0.0460 ± 0.0199` | `0.487` |
| `decorr_4k` (`3.52%`) | `0.8038` / `0.7885` (`+0.0153 ± 0.0045`) | `0.4093` / `0.3538` (`+0.0555 ± 0.0186`) | `+0.0320 ± 0.0203` | `+0.0762 ± 0.0259` | `0.598` |
| `decorr_6k` (`4.63%`) | `0.8115` / `0.7872` (`+0.0243 ± 0.0052`) | `0.4145` / `0.3482` (`+0.0663 ± 0.0213`) | `+0.0263 ± 0.0234` | `+0.0974 ± 0.0311` | `0.858` |
| `m13_40k` (`13.89%`) | `0.7955` / `0.7530` (`+0.0425 ± 0.0067`) | `0.3771` / `0.2869` (`+0.0902 ± 0.0227`) | `−0.0350 ± 0.0263` | `+0.1240 ± 0.0301` | `1.080` |

*(Note: declining `MK` as `rms|fv−mk|` rises is partly natural adaptation to full-vis inputs rather than pure trunk damage, unlike `m13_40k` where `MK` mirror collapsed `−0.0918 ± 0.0384` and `FV` itself lagged **[ran + judgment]**.)*
- **What separates them:** Comparing `1e-5` / `2.5e-5` vs `5e-5` at matched `∑LR` (e.g., `20k` steps at `1e-5–2.5e-5` vs `10k–20k` steps at `5e-5` with cosine decay).

### 2.3 Contradiction to *"5e-5 Does No Damage Through 6,000 Steps"*: Early Epoch-2 / Active-Buffer Fitting Is Already Measurable in `decorr` `[ran]`

Because `decorr` and `both` ran with identical `seed=0, keep=0.02, buffer=16384, workers=12` (verified: identical `windows` counts at every logged step `200..6000`!), their logged training losses are **paired on the exact same minibatches** **[ran]**:
- **Warmup (`200–1000`, `n=5`):** `decorr − both = +0.0031 ± 0.0009`.
- **Epoch 1 steady (`1200–4000`, `n=15`):** `decorr − both = −0.0043 ± 0.0020`.
- **Epoch 2 start (`5000–6000`, `n=6`):** **`decorr − both = −0.0127 ± 0.0041` (`z = −3.10`)**—tripling the moment games were revisited in Epoch 2, at the exact steps where `decorr`'s `val_bce` stopped improving (`0.3879` at 4k → `0.3938` at 5k → `0.3901` at 6k) and `pred_std` rose above baseline (`0.3519` vs `0.3490`) **[ran]**.
- **Direct CPU Stream X-Ray on Worker 0's exact Epoch-2 game stream (`40–60` games/slice, game-cluster boot SE `boot=2000`) `[ran]`:**

| Exact Worker-0 Stream Slice (status at step 6,000) | `n` (`G`g) | `ref405` BCE | `decorr_6k − ref405` | `both_6k − ref405` | `decorr_6k − both_6k` (`z`) |
|---|---:|---:|---:|---:|---:|
| `dec_E2_evicted` (`E2 pos 500..560`, evicted from E2 buf) | `587` (`60`) | `0.4389` | `−0.0203 ± 0.0312` | `−0.0207 ± 0.0209` | `+0.0004 ± 0.0140` (`+0.03`) |
| `dec_E2_active_kept` (`E2 pos 3500..3560`, **active E2 buf**) | `558` (`59`) | `0.3956` | `−0.0450 ± 0.0268` | `−0.0275 ± 0.0188` | `−0.0175 ± 0.0108` (`−1.63`) |
| `dec_E2_active_unkept` (`E2 pos 3500..3560`, **unkept of active E2 buf**) | `744` (`59`) | `0.4029` | `−0.0463 ± 0.0285` | `−0.0228 ± 0.0204` | **`−0.0235 ± 0.0101` (`−2.32`)** |
| `dec_E1_only_kept` (`E2 pos 7500..7560`, E1 kept ~3k ago, not yet E2) | `546` (`58`) | `0.4965` | `−0.0143 ± 0.0283` | `+0.0031 ± 0.0198` | `−0.0174 ± 0.0138` (`−1.27`) |
| `dec_E1_only_unkept` (`E2 pos 7500..7560`, E1 only, unkept) | `702` (`58`) | `0.5085` | `−0.0013 ± 0.0276` | `−0.0020 ± 0.0178` | `+0.0007 ± 0.0162` (`+0.04`) |

Even at `keep=0.02, buf=16384`, `decorr` at `lr=5e-5` creates a **`−0.0235 ± 0.0101` (`z = −2.32`) active-buffer memorization trough over `both` on unkept windows of games sitting in the Epoch-2 buffer**, while showing zero advantage on evicted E2 games (`+0.0004`) or unkept E1-only games (`+0.0007`) **[ran]**. Notice also `decorr`'s trunk drift accelerated linearly from `3.52%` (4k) to `4.63%` (6k) while its cosine with `both_4k`'s clean Epoch-1 direction fell from `0.781` to `0.634` (`both` stayed `0.924`) **[ran]**. `5e-5` is below the *immediate collapse* threshold at 1.24 epochs, not free of buffer/multi-epoch memorization **[judgment]**.

### 2.4 Alternative Explanation #3: `lr1e5` (`keep=0.10, buf=4096, lr=1e-5`) Suppresses Collapse Without Removing Buffer-Chasing `[ran]`

Direct CPU X-ray on Worker 0's exact Epoch-1 frontier for `lr1e5` (`pos ~2,980`, active buffer `~2,890..2,980`) **[ran]**:
- `lr1e5_evicted_E1` (`pos 500..540`, `547` win, `40`g): `lr1e5_6k − ref405 = −0.0043 ± 0.0203` (`z = −0.21`).
- `lr1e5_active_kept` (`pos 2900..2940`, `533` win, `40`g): **`−0.0559 ± 0.0258` (`z = −2.17`)**.
- `lr1e5_active_unkept` (`pos 2900..2940`, `391` win, `40`g): **`−0.0544 ± 0.0316` (`z = −1.72`)**.
- `lr1e5_future_E1` (`pos 3400..3440`, unseen, `622` win, `40`g): `−0.0387 ± 0.0215` (noisy 40-game slice; compare `val_600` overall `−0.0095`, `val_600[::4] −0.0126 ± 0.0122`).
- Moreover, at the **exact same `lr=1e-5` and `6,000` steps**, `lr1e5` drifted **15.7% further in trunk weights than `both`** (`1.587%` vs `1.372%`) while learning less on visible board (`MK−ref` contested `+0.0116` vs `+0.0331`) **[ran]**. Lowering LR to `1e-5` shrinks the active-buffer trough from `~−0.18` (collapse) to `~−0.05` (sub-collapse drag), rather than fixing the underlying correlation **[ran + judgment]**.

### 2.5 Other Unseparated Factors `[ran + read]`

1. **`keep` vs `shuffle_buffer` were moved together** (`0.10 → 0.02` and `4,096 → 16,384`, increasing games/buffer `20×` from `~95` to `~1,900`). What separates them: holding games/buffer fixed at `~1,500–1,900` via higher `keep` + larger buffer (`keep=0.04, buf=32768`) vs lower `keep` + smaller buffer (`keep=0.02, buf=16384`).
2. **Epoch-boundary partial tail batches (`drop_last=False`) hit ONLY `decorr` and `both`:** Testing `StoreSetWindows` with `DataLoader(..., drop_last=False)` at `num_workers=4` directly produced partial tail batches as small as **`6` and `7` windows** (`partial_batches=[237, 6, 32, 34]` at `keep=0.02`; `[7, 47, 26, 70]` at `keep=0.05`) **[ran]**. Both `decorr` and `both` hit 12 such tail batches between steps 4,600 and 5,000 right before `val_bce` bumped up at step 5,000 (`0.3879 → 0.3938` and `0.3905 → 0.3931`) **[ran]**.
3. **Zero seed replication:** All three arms used `seed=0`; `decorr` and `both` shared one minibatch stream, `lr1e5` and `m13-critic` shared another **[ran]**.

---

## 3. How Much Should Be Believed About the Size of the Gain (`+0.093 ± 0.026`)?

### 3.1 Direct Arm-vs-Arm Paired Comparisons on `run-holdout-seg4-fv` (`boot=5000` over games, CPU `bf16`) **[ran]**

| Pair (`A − B`, both FV) | Holdout (`1,894`/`500`) | Contested (`698`/`331`) | Holdout-Mirror (`941`/`250`) | Contested-Mirror (`369`/`175`) | Contested-Heur (`329`/`156`) |
|---|---:|---:|---:|---:|---:|
| **`decorr_6k − both_6k`** | `+0.0070 ± 0.0037` (`z=+1.89`) | **`+0.0147 ± 0.0117` (`z=+1.25`)** | `+0.0147 ± 0.0059` (`z=+2.49`) | `+0.0259 ± 0.0173` (`z=+1.50`) | `+0.0014 ± 0.0160` (`z=+0.09`) |
| **`decorr_6k − lr1e5_6k`** | `+0.0161 ± 0.0052` (`z=+3.13`) | **`+0.0364 ± 0.0169` (`z=+2.15`)** | `+0.0199 ± 0.0079` (`z=+2.54`) | `+0.0391 ± 0.0233` (`z=+1.68`) | `+0.0305 ± 0.0244` (`z=+1.25`) |
| **`both_6k − lr1e5_6k`** | **`+0.0091 ± 0.0031` (`z=+3.00`)** | `+0.0217 ± 0.0113` (`z=+1.91`) | `+0.0052 ± 0.0044` (`z=+1.19`) | `+0.0132 ± 0.0131` (`z=+1.01`) | `+0.0291 ± 0.0191` (`z=+1.52`) |
| **`decorr_6k − m13_40k`** | `+0.0160 ± 0.0057` (`z=+2.78`) | `+0.0374 ± 0.0211` (`z=+1.77`) | `+0.0253 ± 0.0088` (`z=+2.87`) | `+0.0751 ± 0.0330` (`z=+2.27`) | `−0.0001 ± 0.0253` (`z=0.00`) |
| `both_6k − m13_40k` | `+0.0090 ± 0.0059` (`z=+1.51`) | `+0.0226 ± 0.0211` (`z=+1.08`) | `+0.0105 ± 0.0088` (`z=+1.19`) | `+0.0491 ± 0.0325` (`z=+1.51`) | `−0.0015 ± 0.0266` (`z=−0.06`) |
| `lr1e5_6k − m13_40k` | `−0.0001 ± 0.0067` (`z=−0.02`) | `+0.0010 ± 0.0232` (`z=+0.04`) | `+0.0053 ± 0.0098` (`z=+0.55`) | `+0.0360 ± 0.0344` (`z=+1.05`) | `−0.0305 ± 0.0307` (`z=−1.00`) |
| `decorr_6k − decorr_4k` | `+0.0077 ± 0.0042` (`z=+1.82`) | `+0.0051 ± 0.0136` (`z=+0.38`) | `+0.0149 ± 0.0062` (`z=+2.41`) | `+0.0030 ± 0.0182` (`z=+0.17`) | `+0.0019 ± 0.0207` (`z=+0.09`) |
| **`decorr_4k − both_6k`** | `−0.0007 ± 0.0040` (`z=−0.17`) | `+0.0096 ± 0.0121` (`z=+0.79`) | `−0.0001 ± 0.0055` (`z=−0.03`) | `+0.0229 ± 0.0169` (`z=+1.36`) | `−0.0005 ± 0.0168` (`z=−0.03`) |

Pairing cuts SEs nearly **3×** (from `~0.033` unpaired to `0.0117` for `decorr − both` on contested) **[ran]**. Two results jump out:
1. **`keep=0.02, buf=16384` clearly beats `keep=0.10, buf=4096` at both LRs** (`both − lr1e5 = +0.0091 ± 0.0031` holdout `z=+3.00`, `+0.0217 ± 0.0113` contested `z=+1.91`; `decorr − lr1e5 = +0.0161 ± 0.0052` holdout `z=+3.13`, `+0.0364 ± 0.0169` contested `z=+2.15`) **[ran]**.
2. **`decorr` (`5e-5`) over `both` (`1e-5`) is NOT statistically resolved on contested** (`+0.0147 ± 0.0117`, `z=+1.25`, `P>0 = 0.897`), is **zero on heuristic rows** (`+0.0003 ± 0.0048` holdout-heur, `+0.0014 ± 0.0160` contested-heur), and sits entirely on self-play (`+0.0147 ± 0.0059` holdout-mirror, `z=+2.49`) where `decorr` is further along the `FV−MK` ramp **[ran]**.

### 3.2 Credibility Assessment of `+0.093 ± 0.026` **[ran + judgment]**

1. **That a substantial real gain exists is very well supported:** `decorr_6k` clears zero at `z = +3.62` contested / `+4.16` holdout; `both_6k` independently clears `+0.078 ± 0.021` (`z = +3.76`) contested / `+0.026 ± 0.006` (`z = +4.23`) holdout; `contested-mirror` is even stronger (`+0.107 ± 0.039` `decorr`, `+0.081 ± 0.030` `both`); late-game `t=10..16` contested jumps `+0.136` (`0.250 → 0.386`); and calibration improved sharply without overconfidence (holdout `softBCE 0.4815 → 0.4600`, `Brier 0.0588 → 0.0513`, mirror `Brier 0.0624 → 0.0505` with `mean_p = 0.4837` matching `wr = 0.4838`, `val_600[::4]` `T* = 0.965`) **[ran]**.
2. **Three-arm selection bias (winner's curse) is modest (`~+0.003` to `+0.008`), much smaller than for three independent arms `[ran]`:** In a joint `B=5000` game-cluster bootstrap over all three arms simultaneously, the three contested margins vs `iter-405` are strongly correlated (`r(decorr, both) = 0.893`, `r(lr1e5, both) = 0.846`, `r(decorr, lr1e5) = 0.752`). Computing `E[max − true(argmax)]` from this exact 3×3 covariance matrix gives **`+0.0080`** if all 3 arms had equal true margins, **`+0.0047`** if only `decorr == both`, and **`+0.0024`** at the observed gaps (vs `+0.0189` for three independent arms) **[ran]**. Subtracting selection bias still leaves a central estimate around **`~+0.085–0.090`** **[judgment]**.
3. **Fixed-step vs checkpoint selection:** Step 6,000 (`last.pt`) was pre-fixed, and `decorr`'s step 2k–6k contested curve (`0.409, 0.416, 0.408, 0.402, 0.414`, mean `0.410`) shows step 6,000 is not a one-step outlier **[read]**. Under ADR-0125's registered `best.pt` (`val_bce`-picked, step 4k), `decorr` reads `+0.0875 ± 0.0241` (`z = +3.63`) and `both` reads `+0.0686 ± 0.0176` (`z = +3.90`) **[ran]**.
4. **Wide single-bank uncertainty and external-validity limits (the real caveats):**
   - **Precision:** `±0.026` gives a 95% CI of **`[+0.042, +0.144]`** on `run-holdout-seg4-fv`'s population—only `~0.9 SE` above Bar 1's `+0.07` threshold (`P(true > 0.07) ≈ 81%`), so you should believe *"real gain, plausibly `+0.06` to `+0.12`"* rather than pinning `+0.093` as exact **[ran + judgment]**.
   - **Shared bank across decisions:** All 3 arms and `m13-critic` share the same 500 games (`331` contested). Reusing this bank to choose hyperparameters (`keep`, `buf`, `lr`) quietly turns it toward a dev set **[judgment]**.
   - **`K=8` label noise:** On unconditioned `holdout`, exact hypergeometric `K~4` split-half reliability is `0.8116` → Spearman-Brown `K~8` reliability `0.8960` (ceiling `√0.896 = 0.947`) **[ran]**. On `contested` (`0.2 < wr < 0.8`), selecting on noisy `K=8` `wr` attenuates Spearman (redraw-from-`wr` ceiling `0.730 ± 0.015`, `[ran]`, though note conditioning on `wr` induces collider bias in hypergeometric split-half and makes naive redraw an upper-ish guide), so a `+0.085` gain on `K=8` labels implies a larger gain against noiseless full-vis truth **[judgment]**.
   - **Narrow state population:** `run-holdout-seg4-fv` is 100% empty-stack quiescent `MAIN1`, 50% `h0/h1` (26% opponent-turn `MAIN1`), labelled by `iter-405` on the pre-M13 jar; it says **nothing** about non-empty stacks, combat, phase-to-phase calibration, or GAE unbiasedness (Bar 3) **[read + judgment]**.

---

## 4. What Should the Full Run Be?

### 4.1 What Will Go Wrong in a 40,000-Step Run at `decorr`'s Flags That 6,000 Steps Hid

1. **Multi-epoch persistent memorization (`~8.3` epochs at high LR) `[ran + judgment]`:** At `keep=0.02`, 40,000 steps is **`8.26` full epochs** (`~71` windows/game, `~100` in mirror), spending the first **`4.3` full epochs** (steps 1k–20.5k) at `lr = 2.5e-5` to `5e-5` on a 40M-param zero-dropout trunk. Given `decorr` already showed a `−0.0235 ± 0.0101` Epoch-2 active-buffer trough and `−0.0127 ± 0.0041` paired Epoch-2 train-loss drop after just `1.24` epochs, expect persistent game memorization, logit overconfidence (`T*` rising past `1.2–1.5`, `pred_std` inflating), and `val_bce` turning upward around steps 10k–18k (epochs 2–4)—followed by another late cosine-tail partial recovery that masks permanent trunk damage (trunk L2 drift extrapolates to `~12–15%`, matching `m13-critic`'s `13.9%`!).
2. **Eight 5.5-minute buffer-refill stalls + ~96 tiny partial tail batches `[ran]`:** Every `~4,840` steps, `StoreSetWindows` flushes its 16,384-window buffers, yields up to 12 partial tail batches (observed down to **6–7 windows** under `drop_last=False`) that each take a full `lr ≈ 5e-5` AdamW step, and then stalls the GPU `~5.3–6 min` refilling 196,608 windows (`~45–48 min` wasted idle time over 40k steps).
3. **8 hours of 97%-decode-bound runtime for worse generalization `[ran]`:** Timing 100 sampled train games on 1 worker at `keep=0.02` shows `st.game(g)` (zstd+JSON frame decode) is **`97.0%` of `_examples` CPU time** (`5.09s` of `5.24s`; `19.7 g/s` single-worker; `49.1 g/s` at 4 workers on 20 warm stores; `~45 g/s` at 12 workers across 85.1 GB of 1,540 stores exceeding remaining `~32 GB` page cache; peak worker RSS `23.3 GB` from [memory.jsonl](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/m13-critic-diag/memory.jsonl)). Paying 8 hours to pass over 140k games 8.3 times is strictly dominated by fewer epochs at slightly higher `keep` and lower peak LR **[judgment]**.

### 4.2 Recommended Full Run: Exact Flags and Reasoning

**Target regime:** **~2.75 epochs (~20,000 steps)** with **`~1,270` games/worker buffer (`~238` unique games/batch)** and **`lr=2.5e-5` decaying over 20,000 steps (`∑LR = 0.250`)**, so LR stays near `2.0–2.5e-5` across all of unseen Epoch 1 (`steps 0..7,260`), drops below `1.25e-5` as Epoch 2 opens (`step ~10,500`), and anneals cleanly to `0` through Epoch 3 (`steps 14,500..20,000`)—landing trunk drift right in `decorr`'s peak `~3.5–4.5%` band without high-LR multi-epoch memorization **[ran + judgment]**.

Exact flags runnable on commit `97a6c1b`'s `finetune_value.py` (no unbuilt flags required):

```bash
uv run python -m anvil.training.finetune_value \
  --ckpt data/training/big-run/iter-405/train/last.pt \
  --full-vis --trainable value_path \
  --store-glob 'data/trajectories/m13-control-i*' 'data/trajectories/m13-control2-i*' 'data/trajectories/m13-nosearch-i*' \
  --keep 0.03 --shuffle-buffer 16384 \
  --lr 2.5e-5 --warmup 1000 --steps 20000 --schedule-steps 0 \
  --batch 256 --clip 1.0 --workers 12 --seed 0 \
  --val-games 2000 --val-keep 0.06 --eval-every 1000 \
  --bank data/runs/run-holdout-seg4-fv \
  --out data/training/m13-critic-v2
```

**Parameter-by-parameter reasoning:**
- **`--keep 0.03` & `--shuffle-buffer 16384` `[ran + judgment]`:** Gives `~12.9` outcome windows/game (`~18` mirror, `~9` heur/mc), `1 epoch = ~7,260` steps (`~1.81M` outcome windows), **`~1,270` games/worker buffer (`~15,200` games across 12 workers)**, and **`~238` unique games per 256-window batch** (`mean_prior ~7.7` vs `~30` in `m13-critic`, `~5.0` in `decorr` **[ran]**). Cuts runtime 1.5× per step vs `keep=0.02` (`~550–600 win/s` → **`~2.6–2.8h` total for 20,000 steps**, only 2 epoch refills instead of 8; peak worker RSS stays `~23 GB` with `~30 GB` free). *(If the session's live loader edit builds a pre-extracted value-path window shard or fast loader before launching, use `--keep 0.02`—or `k=8`–`12` windows/game—with global i.i.d. shuffling, `--lr 2.5e-5 --steps 20000` (if `k≈12`, 2.8 epochs) or `--steps 15000` (if `keep=0.02`, 3.1 epochs) for ~45–60 min GPU-bound wall time **[judgment]**.)*
- **`--lr 2.5e-5 --warmup 1000 --steps 20000 --schedule-steps 0` `[ran + judgment]`:** `∑LR = 0.250` matches `decorr` at step 5.5k (`0.247`, right at its `0.414` peak) and is `4.6×` larger than `both` at step 6k (`0.054`), while cutting peak LR 2× from `5e-5` (reducing active-buffer chasing in Epoch 1 and ensuring `lr < 1.25e-5` once games repeat in Epoch 2). Do **not** run 40,000 steps at `keep=0.02–0.03` on 140k games (`5.5–8.3` epochs). *(If you strongly want to stay ultra-conservative against Bar 3 trunk drift, `--lr 2e-5 --steps 20000` gives `∑LR = 0.200` and is almost as strong.)*
- **`--val-games 2000 --val-keep 0.06 --eval-every 1000` `[ran + judgment]`:** Evaluates the same `~50,500` windows (`0` extra eval cost) over **3.33× more validation games**, shrinking `val_bce` game-cluster SE `1.83×` (`~±0.007 → ~±0.0038` vs `iter-405`; `~±0.003 → ~±0.0016` between steps) so `best.pt` selection and Bar 2 are far cleaner.
- **Which stores (`1,540` M13 stores, unchanged) `[ran + read + judgment]`:** Keep all three M13 arms (`m13-control`, `m13-control2`, `m13-nosearch`; `140,304` train games). Rationale: (1) this mixture already delivered `+0.107 ± 0.039` on `contested-mirror` and calibrated mirror dead-on (`mean_p = 0.4837` vs `0.4838`, `Brier 0.0505`); (2) restricting to mirror-only halves the corpus to `~70k` games (doubling multi-epoch risk); keep mirror-only as the follow-up arm *only* if Bar 3 (on-policy search-off GAE probe) fails; (3) do **not** mix in `big-run-i*` (`246,706` games) here—it sits on the pre-M13 Forge jar (engine boundary) and its early iterations (`0..250`) are much weaker policies.
- **Two tiny loader fixes worth bundling (since the session is editing those three files right now) `[ran + judgment]`:** (1) pass `drop_last=True` to `DataLoader(train_ds, ...)` (eliminating the 6-window tail batches); (2) wrap `StoreSetWindows._windows()` in a continuous multi-epoch loop inside `__iter__` (keeping `buf` populated across epochs instead of flushing/refilling every epoch—saves ~12–45 min of idle stalls and removes the step-5,000 discontinuity).

### 4.3 In-Run Readings That Catch Late-Run Failure Early `[ran + judgment]`

Add four cheap metrics to `eval_value` / `metrics.jsonl` (each `< 10` lines, negligible cost):
1. **Separate in-buffer gap from multi-epoch memorization gap:** Log a **200-step running mean** of `value_loss` (`train_ema_bce`) AND score a fixed **300-game out-of-buffer train probe** (`train_probe_bce`, same `keep=0.06`, ~7.5k windows) at each eval beside `val_bce`:
   - `train_ema_bce − train_probe_bce < −0.025` → **transient in-buffer chasing** (buffer too small or LR too hot).
   - `train_probe_bce − val_bce < −0.015` (and widening across epochs while `val_bce` stalls/rises) → **persistent multi-epoch memorization** (stop / lower LR / fewer epochs).
2. **Val optimal temperature `T*` and `logit_std`:** Flag `T* > 1.15` or `BCE − TempBCE > 0.005` as early overconfidence (caught `m13-critic` at `T* = 1.57`, whereas clean 6k arms sit at `0.94–1.00`).
3. **Trunk relative L2 drift (`||w − w_0|| / ||w_0||`) & pre-clip `grad_norm` / `clip_frac`:** Flag if trunk drift passes `~6%` while `val_bce` stops improving, or if `clip_frac` spikes.
4. **Masked bank read (`run-holdout-seg4` alongside `run-holdout-seg4-fv`) at evals:** Watching `FV − MK` and `MK − ref` live shows immediately whether visible-board features are degrading (`MK` falling below `iter-405` as in `m13-critic`) vs staying healthy (`MK > iter-405` as in `decorr` and `both`).

---

## 5. Should the Bars Change?

**Keep all four ADR-0125 bars (Addendum 2026-12-08) intact—do NOT relax or drop any bar.** `[read + judgment]`
- **Bar 1 (`contested margin ≥ +0.07` AND `≥ 2 SE`; `holdout margin ≥ −0.01`; gates Layer 3):** Keep unchanged. It cleanly rejected `m13-critic` (`+0.055`, `1.94 SE`), is well-scaled to the bank's `±0.020–0.026` SE, and `decorr`/`both` show a healthy run can clear it. Stick strictly to reading **`best.pt`** (chosen on `val_bce`, never `last.pt` or bank-selected).
- **Bar 2 (`best.pt` lower `val_bce` AND `val_auc` no lower than step 0):** Keep unchanged. It caught `m13-critic`'s residual ranking damage (`AUC 0.8937 < 0.8952`) even when `val_bce` tied step 0 (`0.4024`). Upgrading the val set to `--val-games 2000 --val-keep 0.06` tightens Bar 2's precision without changing its definition (step 0 and `best.pt` are read on the same 2,000 games).
- **Bar 3 (`grad_probe_cross` at `iter-405`: `S(0.9) ≤ 1.5 × S(0.97)`, `noise(0.9) ≥ 10×` under `λ=1`, cross inner product `≥ +2.5 SE`; gates training use):** Keep unchanged—it is the binding gate for GAE. Nothing in `m13-critic-diag` tested step-to-step `V(s_{t+1}) − V(s_t)` unbiasedness across stack/combat/phase boundaries, where `~70%` of `iter-405`'s low-`λ` error lived (`m13-gae-debias`, [record](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L786-L797)) **[read]**.
- **Bar 4 (reported, not gating: self-play bank margins, Ante `corr(raw, ledger)`, value-minus-outcome offset by phase):** Keep unchanged, and fix `ValueEvaluator.example` / `value_pretrain.value_logits` stack rows before running Ante (see §6.4).

**Two targeted additions (tightening, not loosening) `[ran + judgment]`:**
1. **Add a calibration / non-overconfidence gate to Bar 2:** Require optimal temperature `T* ∈ [0.85, 1.15]` (or `val_bce − TempBCE ≤ 0.005`) on the validation set, and report bank `Brier` and `softBCE` beside Spearman in `critic_read.py`. Spearman is blind to logit scale and mean shift, whereas GAE (`V(s_{t+1}) − V(s_t)`) and Ante depend directly on probability calibration (`decorr_6k` and `both_6k` already pass easily with `T* = 0.965 / 0.940` and bank `Brier 0.0513 / 0.0524` vs `0.0588`) **[ran]**.
2. **Add a self-play (`contested-mirror`) sanity floor to Bar 1 (or Bar 3 pre-check):** Require `contested-mirror` margin `> 0` and at least `+0.05` (or `≥ 1.5 SE`). In `m13-critic` (40k), `contested-heur` read `+0.077` while `contested-mirror` was only `+0.031 ± 0.042` (and masked mirror collapsed `−0.092`) **[ran]**; because `run-holdout-seg4-fv` is 50% `h0/h1` (with 26% opponent-turn `MAIN1` quirks), a heuristic-carried margin should not silently gate Layer 3 or GAE.
3. **Holdout-reuse caveat (procedural, no bar change):** `run-holdout-seg4-fv` has now informed decisions across `m13-critic` plus 3 diagnostic arms (24+ eval checkpoints). It remains clean enough for the upcoming registered full run (since `best.pt` is never chosen on the bank), **but** if the critic requires further hyperparameter sweeps after this run, treat `run-holdout-seg4-fv` as a dev bank and rely on Bar 3 + Ante (or a fresh-seed rollout slice) as the uncontaminated arbiter **[judgment]**.

---

## 6. Anything Else Missed or Over-Read

1. **A fixed count of windows per game (`fixed_k`) on-the-fly will NOT speed up the loader `[ran]`:** Line 934 of the 22:13 record lists *"a pre-extracted window shard, or a fixed count of windows a game"* as alternatives to cheapen the loader. Timing `StoreSetWindows` at `97a6c1b` proves **`97.0%` (`5.09s / 5.24s`) of `_examples` CPU time at `keep=0.02` is `st.game(g)` zstd decompression + JSON parsing of the whole game** **[ran]**. Drawing `fixed_k=8` windows on-the-fly still decodes 100% of every game (`~0%` speedup). What *does* help:
   - **Zero-code:** `--keep 0.03–0.04` (linearly 1.5–2× faster, enough for a 2.75-epoch `~2.7h` full run).
   - **Pre-extracted value-path shard:** Measuring 2,000 real windows shows the 13 value-path-only tensors (`entities`, `ent_emb`, `globals`, `players`, `history`, `has_outcome`, `won`, 6 `stack_*`) total only **`4.93 KB/window`** (vs 38 tensors including unused policy/combat/surface/`tgt_allow` fields at `5.56 KB/window` tensor bytes + heavy Python dict/allocator overhead driving `23.3 GB` worker RSS across 196k buffered windows) **[ran]**. One 30-minute pass extracting `~2.5M–3.5M` windows (`~12–17 GB` on disk) enables `~1,800 win/s` GPU-bound training (`~30 min` for 20k steps) with exact global i.i.d. shuffling and zero epoch stalls **[ran + judgment]**.
2. **Real-visibility board skill improved substantially (`+0.033–0.039` contested `MK − ref`), which is good news for Layer 3 `[ran + judgment]`:** Between 30% and 50% of `decorr`/`both`'s contested gain over `iter-405` persists even when the opponent's hand is masked (`both_4k MK = 0.3605`, `+0.0387 ± 0.0156` over `iter-405`; `both_6k MK = 0.3549`, `+0.0331 ± 0.0187`), on top of `+0.045–0.066` (`+0.097` mirror) from reading the opponent's hand. That confirms `iter-405`'s served value head leaves real visible-state ranking on the table too, so Layer 3 (distilling the critic into a real-vis student) has a double runway.
3. **Both `decorr` and `both` shifted mean bank predictions down by `−2.1` to `−3.0pp` between step 4,000 and step 6,000 `[ran]`:** On `holdout-mirror` (`wr_mean = 0.4838`), `decorr` moved from `0.5229` (4k) to `0.4837` (6k) and `both` from `0.5109` (4k) to `0.4870` (6k)—erasing `iter-405`'s `+3.0pp` self-play optimism bias (`0.5141`) while pulling `holdout-heur` (`wr_mean = 0.6393`) slightly lower (`0.6038 → 0.5832`) toward the training mixture's `~0.53` window-weighted mean (`mirror` gets 2× window weight since both seats emit) **[ran]**.
4. **The stack-row gap (`value_logit` with stack vs `value_pretrain.value_logits` without stack) is `0.69–0.92` logits max (`0.16–0.24` RMS) across ALL checkpoints—including `iter-405` itself—on 114 non-empty stack windows of `val_600` (`[ran]`):** `ref405` max `0.922` (RMS `0.205`), `decorr_6k` `0.812` (`0.208`), `both_6k` `0.688` (`0.163`), `lr1e5_6k` `0.688` (`0.168`), `m13_40k` `0.578` (`0.193`). Checking [anvil/ante/ledger.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/ante/ledger.py#L339-L395) confirms `ValueEvaluator.example` omits `STACK_FIELDS` entirely **[read]**, so the Ante read (Bar 4) must wait on adding `stack_fields` to `ValueEvaluator.example` (and `_fill_stack` to `value_pretrain.value_logits`).
5. **Minor logging quirk in `finetune_value.py` (`97a6c1b` lines 442, 484, 491) `[read]`:** Step `s` trains with `lr_at(s)`, increments `step += 1`, then logs `lr_at(step)` (the *next* step's LR; harmless except step `40000` logs `lr: 0.0`).

---

## What I Could Not Check

- **Full `val_600` (`50,572` windows) on CPU for calibration (`T*`) and paired SEs:** Under the 4-thread CPU limit, I scored `val_600[::4]` (`150` games, `2,410` windows, taking `~30s`/checkpoint) and scaled game-cluster SEs to `600` games by `1/2`, rather than scoring all `50,572` windows (`~40 min` across 6 checkpoints).
- **Live GPU throughput, multi-epoch behavior past step 6,000, and working-tree edits:** Hard limits forbade GPU use, training launches, and reading the live edits to `anvil/training/{critic_data,dataset,finetune_value}.py` (all code reads and imports used commit `97a6c1b`). Consequently, the predicted Epoch 2–8 memorization in a 40k-step `decorr` run is inferred from the measured step-6k Epoch-2 buffer trough (`−0.0235 ± 0.0101`), paired Epoch-2 train-loss drop (`−0.0127 ± 0.0041`), and linear trunk drift (`3.52% → 4.63%`), not directly observed past step 6,000.
- **Exact cold-cache 12-worker throughput across all 1,540 stores (`85.1 GB`):** Under the 4-thread limit, I benchmarked `DataLoader` at `num_workers ∈ {0, 2, 4}` on 20 stores (`240` games) plus 1-worker timings across all 1,540 stores (`1,000` windows), and checked `data/runs/m13-critic-diag/memory.jsonl` (`23.3 GB` peak worker RSS).
- **Bar 3 (`grad_probe_cross` on `grad-probe` branch) and Bar 4 (Ante `anvil.ante.certify`):** Outside scope and GPU/branch limits; no diagnostic arm was evaluated on step-to-step GAE gradient direction or Ante draw-node correlation.
- **Intermediate checkpoints (`steps 1k, 2k, 3k, 5k`) and `grad_norm` / optimizer states:** Overwritten on disk (only `best.pt` and `last.pt` exist, and `finetune_value.py` does not log `grad_norm` or save optimizer state).
