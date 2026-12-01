# Independent review by Gemini 4 Neon, 2026-11-30

**Doc status:** record. The review is verbatim below the first section. The first section is this session's check of it.

Asked for on the user's word, through `agy` in read-only plan mode. Scope: the 11-27 audit and its review, the patches since (main, the fork pin, branches `m13-control2` and `audit-arms`), and the plan for the next arms. The reviewer ran no command; it read the trees and a bundle of logs and diffs.

## What was checked here, and what stands

| # | Finding | Checked how | Stands? | Done or routed |
|---|---|---|---|---|
| 1 | On `audit-arms` the trainer loads the checkpoint config's ability table when `--abilities` is absent; `iter-405`'s names the pre-merge table | `iter-405`'s `config.json` reads `abil-cf2ca6ba-b4s-qwen3`; the file exists; the fallback was in `rl.py` | Yes. The `+abil` switch was not off. `m13-control2` is not affected: its trainer loads no table | Fixed on `audit-arms` with a test |
| 2 | Only `control2` takes the 0.05 entropy floor; the soft arm and its ladder keep 0.08 under the same X mask | The script | Yes, as written. Which floor the soft arms take is the user's | Open |
| 2b | `control2` overwrites an `ENT_FLOOR` from the environment | The script | Yes, minor | With the next script edit |
| 3a | A restored AdamW `step` tensor on CUDA fails `opt.step()` | Not run: the box is held quiet. torch's foreach path reads the step by value, which works on any device | Unverified; probably wrong | A GPU step test before any `+optstate` arm |
| 3b | The trainer writes `opt_state.pt` every 200 steps even under `--no-opt-state` | `rl.py`: both `save(save_opt=True)` calls are unconditional | Yes | Before any arm from `audit-arms` |
| 4 | One training seed an arm; the 20,000-game bar measures two checkpoints, not two recipes. The second control is a new baseline, not an attribution. The ladder's rule picks the highest dose not below the reference by 2 standard errors on 2,000 games | The plan and ADR-0135 | A design judgment, and a fair one. The ADR already says the arm bundles and that each arm is one seed | For the user, at the soft arm's scoping |
| 5 | `paired_arms.py` drops drawn games from the paired difference, which is the promotion gate | `_wins` keeps `status == "won"` only | Yes. The record noted its effect on search off's precon leg (+1.11pp paired against +0.36pp over all games) | An instrument change: the user's decision |
| 6a | ADR-0138 says the pin is a boundary only against the Monte Carlo opponent; the mode gate's quiet probe changes served plain and precon games too | ADR-0138, line 22; the 11-27 review named the probe as a boundary | Yes in principle. `m13-ref405-pin` sizes it | ADR-0138 addendum at that read's close |
| 6b | The three references are split across two server trees | True: the Monte Carlo arms were served by main, the re-read by `m13-control2` | Yes. `m13-c2-same` bounds it: 197 of 200 same winners | Noted |
| 6c | `m13-ref405-pin` would lose `REPO` and `STAGES` on a relaunch | The state file's recorded command | No. Both are inside the recorded command, after `env` | None |
| 7a | The frozen-trunk fit used a trunk that had allocation gradients; `m13-nosearch/iter-177`'s had none for 178 iterations | Reasoning | A better test than the one run | With the detach decision |
| 7b | `+detach` gives the head no learning-rate group, and the head moved 0.4% in 65 iterations at the default | The record's measurement; `rl.py` | Yes | An `--alloc-head-lr` before a detach arm |
| 8 | Surface distillation loads the embedding and ability caches once a store and has had no loop smoke | Not re-read | Plausible; the no-smoke part is already in the audit review | Before a `+surf` arm |
| 9.1 | `tuck_filled` can never count: the fallback's indices are always in the set it tests against | `server.py` | Yes. The smoke's counts show `tuck_filled: 0` | Routed: a diagnostic, not a game change |
| 9.3 | A fresh attempt at an iteration unlinks `mu.jsonl` and leaves `mu.jsonl.counts.json`, which the fleet merges into; a retried first iteration could trip the gate on the failed attempt's counts | `selfplay.py` line 2803; `fleet.py` | Yes. It fails safe (a halt) | One line, before the launch; not while a read imports the tree |
| 9.2, 9.4, 9.5, blind spots | Gradient-norm scale across terms, value-path errors uncounted, the probe's partial restore, V-trace under the mask, the floor by segment, the step-size budget, the leaf horizon under soft targets, non-mana X | Not checked | Unverified | The next scoping session, by name |

---

# Independent Review: Audit (2026-11-27), Post-Audit Patches, and M13 Next-Arm Plan

---

## Ranked Findings (Most Consequential First)

### 1. `audit-arms`: `--train-abilities` is NOT off by default — every arm without `+abil` silently trains on the stale pre-merge `b4s` ability table

- **Where:**
  - [.claude/worktrees/audit-arms/anvil/training/rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/rl.py#L1713-L1732) (commit `7b0435e`)
  - [.claude/worktrees/audit-arms/anvil/training/selfplay.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/selfplay.py#L3243)
  - [data/training/big-run/iter-405/train/config.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/training/big-run/iter-405/train/config.json#L1845)
  - [data/embeddings/abil-cf2ca6ba-b4s-qwen3.json](file:///home/tyrathalis/Everything/Projects/Anvil/data/embeddings/abil-cf2ca6ba-b4s-qwen3.json#L1-L10)
- **What was found:**
  - Commit `7b0435e` and `scripts/m13_arms.sh` claim ability-table training is off unless `+abil` (`--train-abilities`) is passed.
  - When `+abil` is omitted, `selfplay.py` omits `--abilities` on the `rl.py` command line (`args.abilities = None`). However, `rl.py:1713` executes:
    ```python
    abil_stem = args.abilities or cfg.get("abilities")
    ```
  - `big-run/iter-405/train/config.json:1845` has `"abilities": "data/embeddings/abil-cf2ca6ba-b4s-qwen3"`, and `abil-cf2ca6ba-b4s-qwen3.{json,safetensors}` **still exists on disk**.
  - Consequently, *any* arm launched from `audit-arms` without `+abil` (including `+optstate`, `+detach`, `+penalty0`, or a bare `control2`/`soft`) will silently load the **pre-merge `b4s` ability table** into `net`, `ref`, and `Featurizer` while the servers serve the **post-merge `m13` ability table** (`abil-cf2ca6ba-m13-qwen3`). Once `cand_abil_proj` moves off zero, the learner and server will disagree on the 162 changed pool keys + 152 new keys in the merged jar.
- **Confidence & Verification:**
  - **High — Verified in code and on-disk config:** Read `rl.py:1713-1732`, `selfplay.py:3243`, `iter-405/train/config.json:1845`, and confirmed `data/embeddings/abil-cf2ca6ba-b4s-qwen3.json` exists on disk.
  - **Inferred:** Mu-recompute tripwire will initially pass on iter 0 only because `iter-405` starts with `cand_abil_proj == 0`, then drift/trip on subsequent iterations as `cand_abil_proj` becomes non-zero on mismatched ability tables.
- **What to do:**
  - Remove `or cfg.get("abilities")` in `rl.py:1713` (require explicit `--abilities` to enable, or add `--no-abilities` and pass it from `selfplay.py` whenever `not args.train_abilities`).
  - Add a unit test with a checkpoint whose `config["abilities"]` points to an existing table, verifying that omitting `--abilities` leaves `abil_stem is None` and `cand_abil_proj.grad` stays zero.

---

### 2. `m13-control2` & `audit-arms`: `m13_arms.sh` sets `--ent-floor 0.05` only on `control2`, leaving `soft` (and its dose ladder) at `0.08` — and clobbers env overrides

- **Where:**
  - [.claude/worktrees/control2/scripts/m13_arms.sh](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/scripts/m13_arms.sh#L24-L31) and [L69](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/scripts/m13_arms.sh#L69) (commit `d336386`)
  - [.claude/worktrees/audit-arms/scripts/m13_arms.sh](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/scripts/m13_arms.sh#L36-L43) and [L96](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/scripts/m13_arms.sh#L96)
  - [anvil/runs.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/runs.py#L1289-L1330)
- **What was found:**
  - On `m13-control2` and `audit-arms`, the X-head mask is unconditionally active. `m13-xmask-smoke` showed that masking X reduces composite entropy by ~33%, causing `--ent-floor 0.08` to bind at 6× higher entropy penalty (`ent_pen` `0.00208` vs `0.00033`).
  - Yet `m13_arms.sh` only sets `ENT_FLOOR=0.05` inside the `control2)` case branch (`m13_arms.sh:26`). The `soft)` branch (used for both the soft-target dose ladder and the full `m13-soft` arm) and `nosearch)` inherit `${ENT_FLOOR:-0.08}` at line 69/96.
  - Because `m13-soft` is compared directly against `m13-control2`, running `soft` on `m13-control2`'s branch as written will silently confound the soft-target effect with a binding `0.08` entropy floor.
  - Even setting `ENT_FLOOR=0.05` in the shell environment before `anvil.runs launch` is unsafe: `anvil.runs relaunch` re-executes the recorded `argv` without the launch environment (`runs.py:1289-1330`), and `control2)` unconditionally overwrites any env `ENT_FLOOR` anyway. (The same env-loss caveat applies to `audit-arms`'s usage comment at `m13_arms.sh:27` telling users to pass `NAME` in the launch command's env prefix — it must be inside `argv` via `env NAME=...` or a CLI flag to survive `relaunch`.)
- **Confidence & Verification:**
  - **High — Verified in code:** Read `m13_arms.sh` on `main`, `control2`, and `audit-arms`, plus `runs.py:1289-1330`.
- **What to do:**
  - Change the default at line 69/96 on `m13-control2` and `audit-arms` to `${ENT_FLOOR:-0.05}` (or set `ENT_FLOOR=${ENT_FLOOR:-0.05}` for `control2|soft|nosearch`, leaving `0.08` only for `control` if reproducing pre-mask runs).

---

### 3. `audit-arms`: `load_opt_state_compat` moves AdamW's `step` tensor to CUDA (untested on GPU) and `rl.py` writes 580 MB `opt_state.pt` every 200 steps even under `--no-opt-state`

- **Where:**
  - [.claude/worktrees/audit-arms/anvil/training/rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/rl.py#L277-L280), [L3049-L3050](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/rl.py#L3049-L3050), and [L3117](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/rl.py#L3117) (commit `51c606f`)
  - [.claude/worktrees/audit-arms/tests/test_audit_opt_state.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/tests/test_audit_opt_state.py#L90-L116)
  - [.claude/worktrees/audit-arms/anvil/training/selfplay.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/selfplay.py#L3562-L3598)
- **What was found:**
  - `load_opt_state_compat` calls `opt.load_state_dict(saved)` and then explicitly moves **every** tensor in `opt.state` — including AdamW's scalar `step` tensor — to `device`:
    ```python
    for st in opt.state.values():
        for k, v in st.items():
            if torch.is_tensor(v):
                st[k] = v.to(device)
    ```
  - In PyTorch 2.x, `torch.optim.AdamW` with default `capturable=False` expects `state["step"]` to remain on **CPU** (PyTorch's own `load_state_dict` moves `exp_avg`/`exp_avg_sq` to the param device while keeping `step` on CPU). Moving `step` to CUDA causes `opt.step()` to fail on the first step under default `foreach=True, capturable=False` (`state_steps` must not be CUDA tensors).
  - `test_audit_opt_state.py` only tests `device="cpu"` and never calls `opt2.step()` after restore; no CUDA smoke was run on `audit-arms`.
  - Independently, `rl.py:3050, 3117` calls `save(save_opt=True)` unconditionally every 200 steps and at exit even when the loop runs with `--no-opt-state` (the default on `audit-arms`). `selfplay.py:3596-3597` only unlinks `opt_state.pt` *after* the iteration is accepted; if an iteration crashes or hits `GUARD HALT` (`selfplay.py:3562-3572`), the 580 MB file is left on disk, and every 200 steps pays an unnecessary 580 MB disk write.
- **Confidence & Verification:**
  - **Verified in code:** `rl.py:277-280` unconditionally moves all tensors including `step` to `device`; `test_audit_opt_state.py:103` runs CPU-only without calling `opt2.step()`; `rl.py:3050, 3117` has no flag to suppress `save_opt`.
  - **Inferred (high confidence):** PyTorch 2.x default `AdamW(capturable=False)` rejects CUDA `step` tensors in `opt.step()` on GPU.
- **What to do:**
  - Skip `k == "step"` in the `.to(device)` loop (or delete lines 277–280 entirely, since `opt.load_state_dict` already places each state tensor on its parameter's device while keeping `step` on CPU).
  - Test `load_opt_state_compat` + `opt2.step()` on CUDA before launching `+optstate`.
  - Pass `--save-opt-state` (or `--no-save-opt-state`) to `rl.py` so `--no-opt-state` runs skip writing `opt_state.pt` altogether.

---

### 4. Experimental design: single-seed arm variance vs. 20k-game H2H precision, 5-way bundling in `m13-control2`, and an underpowered/inverted `m13-soft` dose ladder

- **Where:**
  - [docs/design/m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L64-L143)
  - [docs/decisions/ADR-0135-m13-build3-arms.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L120-L150) and [L220-L280](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md#L220-L280)
  - [docs/design/m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L330-L410)
- **What was found:**
  1. **Evaluation precision mistaken for treatment-effect precision (N=1 training seed):** The 20,000-game H2H read (`m13-control2` vs `m13-control/iter-064`) drives *evaluation* SE down to ~0.28pp (`bar = 0.55pp ≈ 2 SE`). That measures whether *checkpoint A* beats *checkpoint B*, not whether *recipe A* beats *recipe B*. Each arm is a single RL trajectory (`N=1` seed) starting from `iter-405`. On `m13-control`, 65 iterations produced 17% cast-decision disagreement with `iter-405` while moving only +0.30pp against the plain heuristic. Two identical recipes with different training seeds easily drift by ±0.5–1.5pp in H2H against each other; a 20k-game H2H will call that drift "3–5σ significant" and treat it as recipe attribution.
  2. **`m13-control2` bundles 5 changes and compares against an asymmetrically generated `m13-control`:**
     - Bundled into `control2`: (a) X-head mask, (b) entropy floor `0.08 → 0.05`, (c) trajectory-averaged + IS-weighted loss (`ed38a10`), (d) attack-target self-mask + `_surface_decode` double-temperature fix, (e) fork pin `24598437de` (MC rollout seat isolation, `playableModes` quiet probe, crew/saddle remap).
     - Asymmetric generation history vs `m13-control`: `m13-control` ran iters 0–56 *without* the attack-target mask (then rewound iter 60→56), absorbed ~38 yield-slowed clock draws before the yield guard existed, had ~33k/iter broken MC-rollout bridge fallbacks (`-1.42 ± 0.55pp` weaker MC opponent during self-play), and used seed base `20261201` vs `20261204`.
     - Therefore: `control2` is a valid **new baseline** for downstream arms (`soft`, `audit-arms` switches), *not* an attribution test of the audit fixes. If `control2` beats `control` by +0.8pp, you cannot tell whether that came from the X mask, the lower entropy floor, the loss weighting, the cleaner MC opponent in self-play, or seed noise; if it ties, positive and negative effects inside the bundle could be canceling (e.g., cleaner X-mask helping while `ent_floor 0.05` or `ed38a10`'s effective step-size shift hurts).
  3. **The `m13-soft` dose ladder (`ADR-0135 §6`) is systematically biased toward picking an overly aggressive dose:**
     - The plan runs three 24-hour arms (~18 iterations each, ~4 of which are replay-buffer warmup) at `soft_frac ∈ {0.02, 0.05, 0.15}`, reads each at **2,000 games against the plain heuristic** (1 SE ≈ 1.1pp unpaired, ~0.8–1.0pp paired; 2 SE ≈ 1.6–2.2pp), and picks *"the highest dose that is not below the reference by 2 SE"*.
     - That selection rule has the burden of proof backwards for a stability-sensitive term (cf. ADR-0111's dose-collapse warning): at 18 iterations and 2,000 games, a harmful `0.15` dose that is −1.5pp worse (or has not yet had time to collapse) easily stays within 2 SE and beats a safe `0.02` dose automatically.
- **Confidence & Verification:**
  - **Verified in docs:** Exact parameters, bars, iteration histories, and selection rules checked in `m13-plan.md`, `ADR-0135`, and `m13-running-record.md`.
  - **Inferred (statistical):** Single-seed RL variance vs 20k H2H SE and 2k-game power calculations.
- **What to do:**
  - Treat `control2` strictly as the **new baseline** rather than a diagnostic of the bundle; keep the 20k H2H against `control/iter-064` only as a regression check, not a causal claim about the individual fixes.
  - Before trusting a `±0.6pp` single-seed H2H result between `soft` and `control2`, either require a larger practical bar (or paired win against `iter-405` across all three opponents, not just H2H against one seed) or plan a second seed if a key arm lands in the 0.5–1.5pp grey zone.
  - For the `soft` dose ladder: do **not** pick "highest dose not losing by 2 SE" on a 2k-game heuristic read. Use the 24h rungs only to reject doses that move `kl_mu`, `ent`, `casts/g`, or `soft_share` out of envelope, and compare candidate doses directly H2H against `control2` at the same iteration (or pick the highest-scoring dose with a positive/flat point estimate, defaulting downward on ties).

---

### 5. `scripts/paired_arms.py` drops draws from the paired denominator — biasing the primary promotion gate in favor of stall/window-cap draws

- **Where:**
  - [scripts/paired_arms.py](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/paired_arms.py#L23-L30) and [L56-L57](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/paired_arms.py#L56-L57)
  - [scripts/m13_promo_read.sh](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_promo_read.sh#L33) and [L88](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_promo_read.sh#L88)
  - [docs/design/m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L334-L335) (`m13-nosearch` precon read)
- **What was found:**
  - `_wins()` in `paired_arms.py` filters to `if g.get("status") != "won": continue`, discarding `draw` along with `crash` and `yield_clock`. Paired diff (`paired_arms.py:56`) intersects the remaining seeds (`sorted(a & b)`).
  - Consequently, any seed where the candidate model stalls into a 500-turn/window-cap `draw` (whereas `iter-405` lost cleanly) is **removed from the paired comparison**, inflating the paired winrate difference relative to actual winrate (`model_wins / non_void_games` in `arms_report.py`).
  - This already visibly skewed `m13-nosearch`'s promotion read on precons (`m13-running-record.md:334-335`): `arms_report` showed `0.5064` vs `0.5028` (**+0.36pp**), yet `paired_arms.py` reported **+1.11 ± 0.68pp** because `m13-nosearch` drew 99 games vs `iter-405`'s 25 (converting ~74 losses into excluded draws).
  - `m13_promo_read.sh` uses `paired_arms.py` as the official promotion gate against `iter-405`.
- **Confidence & Verification:**
  - **High — Verified in code and running record:** Read `paired_arms.py:23-65`, `m13_promo_read.sh:33,88`, and `m13-running-record.md:334-335`.
- **What to do:**
  - In `paired_arms.py`, exclude only voided games (`crash*`, `yield_clock`), and score genuine `status == "draw"` games as `0.0` (matching `arms_report.py` and RL's cap-aware zero reward) or `0.5` (matching `h2h_read.py`), matching the gate definition explicitly. Print draw counts for both A and B on the paired summary line.

---

### 6. ADR-0138 understates fork pin `24598437de`'s boundary, and `m13-ref405-pin` introduces a serving-code split across the three promotion references (plus a `relaunch` hazard)

- **Where:**
  - [docs/decisions/ADR-0138-m13-rollout-seat-isolation-pin.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0138-m13-rollout-seat-isolation-pin.md#L22) and [L45](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0138-m13-rollout-seat-isolation-pin.md#L45)
  - [04-fork-pin.diff](file:///home/tyrathalis/.cache/claude-tmp/claude-1000/-home-tyrathalis-Everything-Projects-Anvil/6379f173-11b9-4f32-bc51-c04459014cbe/scratchpad/neon-bundle/04-fork-pin.diff#L749-L830) (Forge commit `1fd4294f3b`)
  - [.claude/worktrees/control2/scripts/m13_promo_read.sh](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/scripts/m13_promo_read.sh#L23-L26)
  - [docs/design/m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L399) and [L410](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L410)
- **What was found:**
  - ADR-0138 states that pin `24598437de` is a comparison boundary *"only for games that run Forge's Monte Carlo AI"*, and that plain-heuristic and precon references remain comparable across jars.
  - That is contradicted by Forge commit `1fd4294f3b` (`Surfaces.playableModes`), which wraps mode-probe evaluation in `withScratchRng` + `AiCardMemory.snapshotAll/restoreAll` + target save/restore. Because every served `mtg.surface.mode` window shifts mainline RNG relative to the old jar, `24598437de` breaks seed-by-seed pairing on plain and precon games too.
  - The 11-30 evening record (`m13-running-record.md:410`) noticed this and launched `m13-ref405-pin` (`STAGES="plain pc"`) **from `.claude/worktrees/control2`** (which includes the attack-target self-mask), whereas the MC reference `pamcckarm-*` (`0.4980`) was generated earlier on `main` (without the self-mask). That leaves the three promotion references split across two server codebases.
  - Meanwhile, `scripts/m13_promo_read.sh:24-25` on `m13-control2` still hardcodes the pre-pin `REF_PLAIN` and `REF_PC` paths (only `REF_MC` is env-overridable via `:-`).
  - Finally, `m13-ref405-pin` was launched with `REPO` and `STAGES` in the shell environment (`m13-running-record.md:410`); if `anvil.runs relaunch` ever triggers on it, `runs.py:1289-1330` will drop those env vars and silently re-run from `main` across all three stages (`plain pc mc`).
- **Confidence & Verification:**
  - **High — Verified in code and docs:** Read `04-fork-pin.diff` (`1fd4294f3b`), `ADR-0138`, `m13_promo_read.sh:23-26`, `m13-running-record.md:399,410`, and `runs.py:1289-1330`.
- **What to do:**
  - Amend ADR-0138 to record that `1fd4294f3b` makes `24598437de` a boundary for served plain/precon reads as well.
  - Update `m13_promo_read.sh` on `m13-control2` to point `REF_PLAIN` and `REF_PC` to `m13-ref405-pin` (and make them env-overridable like `REF_MC`).
  - Note the minor server-code difference between `pamcckarm-*` (pre-self-mask) and `m13-ref405-pin` (self-masked) — or re-run `mc` under `control2` if strict parity is wanted; and avoid relying on env vars for `REPO`/`STAGES` on `anvil.runs`-managed jobs.

---

### 7. Allocation-detach (`+detach`): the 11-30 frozen-trunk fit tested the wrong trunk, and `+detach` leaves `alloc_head` LR-starved on a drifting trunk

- **Where:**
  - [docs/design/m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md#L397-L398)
  - [docs/design/m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md#L127-L133)
  - [.claude/worktrees/audit-arms/anvil/training/rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/rl.py#L1759-L1776)
- **What was found:**
  1. **Wrong trunk for the frozen-trunk test:** On 11-30, a fresh logistic head was fit on `m13-control/iter-064`'s frozen `[STATE]` trunk (`OOF AUC 0.694` vs loop head `0.749`) to probe whether detaching `alloc_head` hurts pivotality signal. Aside from the sample-size confound noted in the record (1,228 positives vs 65 iterations), `m13-control/iter-064`'s trunk **already received 405 + 65 iterations of allocation gradients**. Testing a fresh head on an *already alloc-trained trunk* cannot tell you whether a trunk trained *without* allocation gradients retains pivotality signal. (By contrast, `m13-nosearch/iter-177` actually has a trunk trained for 178 iterations with zero allocation gradients — fitting a probe on `m13-nosearch/iter-177` vs `m13-control/iter-064` would directly test whether policy-only trunk drift erases pivotality signal.)
  2. **Missing `--alloc-head-lr` on `+detach`:** The same 11-30 check measured that `alloc_head.weight` moved only `0.045 / 10.7` (**0.4%**, cosine `0.99999`) across all 65 iterations of `m13-control`, because `alloc_head` sits in default `--lr 1e-5` with tiny calibrated weight (`w_alloc ≈ 0.00058`). When `value_head` was detached from the trunk (ADR-0119 rung 2), `rl.py:1759-1763` explicitly gave `value_head` its own `10×` learning rate (`--value-head-lr 1e-4`) because a detached head at `1e-5` could not track a moving trunk. `+detach` (`--alloc-stopgrad-trunk`) adds no `--alloc-head-lr` group, so `alloc_head` will sit virtually frozen while the trunk drifts underneath it.
- **Confidence & Verification:**
  - **High — Verified in code and record:** Read `rl.py:1759-1795`, `m13-arms.sh:73`, and `m13-running-record.md:397-398`.
  - **Inferred:** If `+detach` loses or its `alloc` AUC drifts downward over an 84h arm, you won't know whether trunk representation lacked pivotality or `alloc_head` was simply LR-starved at `1e-5`.
- **What to do:**
  - Before running `+detach`, run the cheap offline frozen-trunk probe on `m13-nosearch/iter-177` (a genuinely alloc-gradient-free trunk) alongside `m13-control/iter-064`.
  - Add `--alloc-head-lr` (analogous to `--value-head-lr`, e.g., `1e-4`) to `rl.py` and wire it into `+detach` (or `+detach=<lr>`).

---

### 8. `audit-arms`: `OnlineSurfaceDistill` (`+surf`) has zero loop smoke and loads `EmbeddingCache` + `AbilityCache` redundantly once per replay store

- **Where:**
  - [.claude/worktrees/audit-arms/anvil/training/surface_distill.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/surface_distill.py#L364-L383) (commit `80045bd`)
  - [.claude/worktrees/audit-arms/anvil/training/rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/training/rl.py#L2140-L2160)
- **What was found:**
  - In `OnlineSurfaceDistill.__init__`, lines 364–365 load `self.embed = EmbeddingCache(...)` and `self.abil = AbilityCache(...)`. Then inside the `for si, run in enumerate(runs):` loop (5 stores under `--replay 4`), line 373 constructs `SubRowFrames(p, embedding_stem, abilities_stem, ...)` — which loads **another full copy** of both Qwen3 2560-dim embedding and ability tables from disk before lines 377–378 immediately overwrite `ds.embed = self.embed; ds.abil = self.abil` to discard them.
  - On a 5-store replay window, that performs 6 full table loads (5 wasted) in the main learner process before GC reclaims them — increasing startup time and peak RSS right next to the 24 GB memory floor.
  - Additionally, `+surf` has only a 1-group synthetic CPU unit test (`test_audit_surface_distill.py`), with zero end-to-end loop smoke verifying real `-searchsurf` sub-rows, `AuxShare` calibration, `gn_surf_distill`, or memory footprint. (Note also that `rl.py:2154-2155` logs honestly that `OnlineSurfaceDistill` draws evenly across stores ignoring `--weights`, meaning stale replay stores get equal weight to the fresh store.)
- **Confidence & Verification:**
  - **High — Verified in code:** Read `surface_distill.py:350-386`, `rl.py:2140-2160`, and `03-audit-arms.diff`.
- **What to do:**
  - Allow `SubRowFrames.__init__` to accept pre-loaded `embed`, `abil`, `methods` objects so it skips disk loads when called from `OnlineSurfaceDistill`.
  - Run a 1-iteration GPU smoke on a real search store before launching `+surf`, checking peak RSS, `surf_distill_share`, `gn_surf_distill`, and `surf_distill_top1`.

---

### 9. Audit inaccuracies & smaller verified bugs across `main`, `m13-control2`, `audit-arms`, and fork pin `24598437de`

1. **Audit's `mull_tuck` claim is wrong, and `server.py`'s `tuck_filled` diagnostic is broken:**
   - **Where:** [.claude/worktrees/audit-fixes/docs/design/anvil-audit-2026-11-27.md](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-fixes/docs/design/anvil-audit-2026-11-27.md#L69-L71), [.claude/worktrees/control2/anvil/bridge/server.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/anvil/bridge/server.py#L829-L858), [.claude/worktrees/control2/anvil/policy/sampling.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/anvil/policy/sampling.py#L25-L43), [.claude/worktrees/control2/anvil/policy/model.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/anvil/policy/model.py#L958-L960).
   - **Verified in code:** The audit listed `mull_tuck` as *"verified on `tgt_*`, which already trains on every cast window"*. In reality, `mull_tuck` is **not** in `_TASK_HEADS` (`sampling.py:25-43`), so it is never sampled or trained in RL. At serve time (`server.py:829-858`), `choice == 0` so `src_vec` is all zeros (`model.py:958-960`) and `tgt_query` carries no task embedding — `mull_tuck` is running out-of-distribution on a spell-cast target decoder. Worse, `server.py:857` computes `tuck_filled` as `idxs[-1] not in id_of.values()`, but `id_of` maps every `"Name (id)"` hand card to `0..n_hand-1` (`server.py:836-839`), so hand-order fallback fills (`server.py:850-854`) are *always* in `id_of.values()` and `tuck_filled` silently reports `0` even when the decoder produced zero valid hand picks.
   - **Fix:** Track `n_from_decoder = len(idxs)` before the fallback loop (`server.py:849`) and increment `tuck_filled` when `n_from_decoder < k`. Record `mull_tuck` as untrained/OOD (currently falling back largely to hand order).

2. **`rl.py`: `gn_last` (segment-0 trunk gradient norms) under-reports `gn_distill`, `gn_alloc`, and `gn_soft` on multi-segment trajectories after `ed38a10`:**
   - **Where:** [.claude/worktrees/control2/anvil/training/rl.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/anvil/training/rl.py#L2300-L2400) (commit `ed38a10`).
   - **Verified in code:** `ed38a10` divides each segment's `distill`, `alloc`, and `soft` sums by the trajectory-wide count (`traj_distill_n`, `traj_alloc_n`, `traj_soft_n`) so multi-segment trajectories average per-window across the whole game. `trunk_grad_norm` (`gn_*`) is still measured on segment 0 only (`si == 0`). When a trajectory has `S > 1` segments, segment 0's term is scaled by `seg0_n / traj_n` (~`1/S`), so `gn_distill`, `gn_alloc`, and `gn_soft` are systematically shrunk relative to single-segment `gn_pg` (which is normalized by `T_seg / T_traj` too, wait — `pg` and `v` are also scaled by `1/T_traj`, so all trajectory-averaged terms shrink by `~1/S` on `si == 0`, whereas `gn_anchor` and `gn_surf_distill` are measured on their full batches, making cross-term `gn_*` comparisons between trajectory terms and full-batch aux terms skewed by `1/S`!).
   - **Fix:** Note the `1/S` factor when reading `gn_pg`/`gn_distill`/`gn_alloc`/`gn_soft` against `gn_anchor`/`gn_surf_distill` (or scale segment-0's `gn_*` by `traj_n / seg0_n` for apples-to-apples per-trajectory magnitude).

3. **`selfplay.py`: unlinking stale `mu.jsonl` on a fresh attempt leaves `mu.jsonl.counts.json` behind, which `fleet.py` merges into:**
   - **Where:** [.claude/worktrees/control2/anvil/training/selfplay.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/anvil/training/selfplay.py#L2802-L2803), [anvil/bridge/fleet.py](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/bridge/fleet.py#L142-L149).
   - **Verified in code:** When starting a fresh iteration attempt (not a resume), `selfplay.py:2802-2803` unlinks any stale `mu.jsonl`, but does **not** unlink `mu.jsonl.counts.json`. `fleet.py:142-149` merges new server counts into any existing `counts.json`. If attempt 1 of iter 0 crashed with fallbacks and was retried fresh, attempt 2 inherits attempt 1's `fallbacks_total` and can falsely trip `first_iteration_gate`.
   - **Fix:** Unlink `Path(str(mu_path) + ".counts.json")` alongside `mu_path` at `selfplay.py:2803`.

4. **`server.py`: exceptions in `anvil.value` / `anvil.alloc` are excluded from `model_errors`, and `rl.py` `path_grad_norms` omits `abil_proj`:**
   - **Where:** [.claude/worktrees/control2/anvil/bridge/server.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/control2/anvil/bridge/server.py#L1220-L1241), [01-main-since-audit.diff](file:///home/tyrathalis/.cache/claude-tmp/claude-1000/-home-tyrathalis-Everything-Projects-Anvil/6379f173-11b9-4f32-bc51-c04459014cbe/scratchpad/neon-bundle/01-main-since-audit.diff#L300-L309), [.claude/worktrees/audit-arms/anvil/policy/model.py](file:///home/tyrathalis/Everything/Projects/Anvil/.claude/worktrees/audit-arms/anvil/policy/model.py#L183).
   - **Verified in code:** `_value_answer` catches exceptions and increments `self.fallbacks` without incrementing `self.model_errors` (unlike `_model_answer`), so `serve_health()`'s `model_errors_total` misses value/alloc exceptions. Separately, `path_grad_norms` (landed on `main` as a dead-param detector) buckets `surf_*` but misses `abil_proj` (the surface decoder's ability projection at `model.py:183`).

5. **Forge `1fd4294f3b` (`Surfaces.playableModes`): partial SA state restoration on mode probe:**
   - **Where:** [forge-ai/src/main/java/forge/ai/anvil/Surfaces.java](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/Surfaces.java#L1405-L1520).
   - **Verified in code:** `SpellAbility.resetTargets()` allocates a fresh `TargetChoices` (`SpellAbility.java:1811`), so the saved `TargetChoices` snapshot is safe from in-place mutation. However, `restoreAct` only restores `activatingPlayer` when `savedAct != null` (so a previously-`null` `activatingPlayer` stays populated after the probe), and it only walks the linear `getSubAbility()` chain without restoring `xManaCostPaid`/`dividedValue` or nested `additionalAbilityLists`. Low immediate risk because `playableModes` runs before X/division payment, but worth knowing if mode-probe side-effects ever resurface.

6. **Audit claims verified in code (closing `audit-review-2026-11-27.md`'s "Not re-checked" list):**
   - **All representation/engine claims verified true:**
     - `ObsSnapshot.java:228-239` drops `SpellAbility` targets on the stack (only handles `Card` and `Player`).
     - `ObsSnapshot.java:308-313` returns `getPaperCard().getName()` (front face / Clone name).
     - `ObsSnapshot.java:88-116, 247-305` omits commander damage, live keywords, dynamic types, and `maxLandPlays`.
     - `anvil/encoder/transform.py:41-72, 144, 403-437, 482-494` drops `ent["cnt"]` (counters only used in `attack_target_ok` / `_dedup_key`), drops `player["cnt"]`, and collapses `player["mana"]` into one scalar; `anvil/state/tokens.py:126-131` drops `hist[..., 2]` (host row).
     - `anvil/policy/model.py:821-825, 958-960` conditions `tgt_*` and `x_head` only on host `ent_out`, blind to `sa_proj`.
     - `AnvilRun.java:2656-2677` determinization reshuffles revealed opponent hand cards and own library; `SearchDirective.java:161-184` has the `-searchleaf next` MAIN1-vs-pass horizon asymmetry.
     - `data/training/m13-control/iter-000/train/config.json:1749-1754` confirms `"sched": true` with `sched_lr: 0.0` (dead `sched_carry="auto"` still running on every M13 iteration).
   - **Already-known audit errors confirmed:** The tau-slide claim (`0.029 → 0.0078`) was a 5-point sampling artifact (debunked in the 11-28 addendum), and the audit's original X-mask used text matching on `" X "` instead of the Forge engine flag (caught in `audit-review-2026-11-27.md` and fixed cleanly via Forge `3e576a49e7` `hasX`).

---

## Blind Spots (Questions Nobody in the Documents Is Asking)

1. **How does masking the X head change V-trace importance ratios ($\rho_t, c_t$) and effective credit-assignment horizon?**
   - Removing spurious `lp_x` from 99%+ of cast windows shrinks per-window $|\log(\pi/\mu)|$, which increases unclipped $c_t = \min(\bar{c}, \rho_t)$ across replay iterations (`--replay 4`). Nobody checked whether `m13-xmask-smoke` changed `clip_frac`, effective trace length, or `kl_mu` scaling over a full 4-iteration replay window (the smoke ran 1 iteration on a single store).
2. **Is `ent_floor 0.05` still binding on *late-game / low-branching segments*?**
   - `rl.py` applies the entropy floor per **128-window segment** (`ent_hinge = relu(ent_floor - ent_seg)`), not per iteration mean. Even if the iteration mean entropy is `~0.11`, low-branching late-game or combat-light segments can still sit below `0.05` and continuously receive artificial noise gradients. Neither `m13-xmask-smoke` nor `m13-plan.md` reports the fraction of segments hitting the hinge.
3. **Why did `m13-control` move only +0.30pp on plain heuristic across 65 iterations — is the recipe step-size/data-starved (`--trunk-lr 3e-6`, 480 games/iter) or saturating the 113-deck Duel Commander pool?**
   - Every hypothesis in M13 attributes the flat curve to loss terms (`soft`, `alloc`, `abil`, `surf`, `optstate`, `penalty0`). Nobody checks whether `trunk_lr = 3e-6` × ~65 iterations × 480 games/iter simply has too small a total parameter-displacement budget to move a 50M-param policy by >1pp regardless of auxiliary terms, or whether the 113-deck pool + fixed heuristic opponents have a low ceiling without higher diversity or larger batch/LR.
4. **Does `-searchleaf next`'s MAIN1-vs-pass horizon asymmetry bias `soft_target_kl`?**
   - `SearchDirective.java:161-184` evaluates a cast in MAIN1 at the *next* MAIN1 window (same turn, after spell resolves) whereas `pass` advances across phases/turns. `soft_target_kl` tilts the policy toward *every* searched candidate's value estimate — not just the 6% of windows crossing the `0.06` acting bar. A small systematic bias in value estimates between "stay in MAIN1" and "pass to next phase" (which `distill` mostly filtered out via the `0.06` bar) will now enter the policy at 100% of searched windows under `m13-soft`.
5. **Non-mana X costs remain silently unsupported across the board:**
   - Forge `3e576a49e7` made `CastPlanRealizer.readsX(sa)` and `tryApply` consistent with each other by both checking only `CostPartMana` (`xCount > 0`). That fixed the audit's mismatch, but spells with non-mana X costs ("pay X life", "exile X cards") still receive no X from `CastPlan` and fall through to Forge's chooser.

---

## Checked and Found Clean

- **`main` (`c360e19^..main`, `01-main-since-audit.diff`):**
  - `anvil/runs.py` quick-failure race fix (`e7ccb62`): exit code and `last_exit_code` propagation are clean.
  - `anvil/training/gpu_yield.py` (`graphics_by_memory`): cleanly handles NVIDIA query parsing and avoids false yields.
  - `anvil/bridge/fleet.py` (`check_ports_free` grace window): clean retry loop; no stale socket leak.
  - `anvil/bridge/harness/orchestrator.py` (`generation_tail`, `resume` group handling, `shelve_counts`): verified that worker crash + re-queue (`orchestrator.py:654-690`) does **not** double-count games in `exits` because `todo = todo[1:]` excludes a twice-crashed skipped game before re-queueing.
  - `scripts/h2h_read.py` resume support: cleanly reuses completed spans and preserves seat-swapped pairing.
  - `anvil/training/selfplay.py` `first_iteration_gate`: fires once on the first iteration (`gate_open = False` after), forces `"halt"` even under `guard_action="rollback"`, and triggers cleanly on `fallbacks_total` or `tripwire_viol` (modulo the stale `counts.json` caveat in Finding 9.3).
- **Fork pin (`68168fb214..24598437de`, `04-fork-pin.diff`):**
  - `PlayerControllerAnvil.bridged()` gating across priority, combat, surfaces, and pay: cleanly routes non-bridged search-copy opponents to Forge's local AI without touching the gRPC bridge.
  - `GameCopier.lenientMap` + `NoCounterpart` skip counters (`a60b3e1ea2` / `04-fork-pin.diff`): cleanly replaces silent NPE/fallback drops with bounded skip accounting.
  - `CastPlanRealizer.readsX(sa)` (`3e576a49e7`) matches `tryApply` on mana-X spells, and `Obs.java` + `featurize.py` wire `hasX` end to end without breaking older stores (defaults to `True` when the field is absent).
  - `SpellAbility.resetTargets()` (`SpellAbility.java:1811`): verified it allocates `new TargetChoices()`, so `Surfaces.playableModes`'s snapshot/restore does not alias mutated target objects.
- **`m13-control2` (`main..m13-control2`, `02-m13-control2.diff`):**
  - `anvil/training/search_join.py` (`acted_override`): cleanly strips `"x"` before rebuilding `rec2` so overriding a cast to pass or a non-X candidate never leaks a stale `x` label into `composite_logp`.
  - `anvil/policy/model.py`: attack-target self-mask (`ATK_TGT_MASK` on `atk_tgt_logits`) and `_surface_decode` double-temperature fix are both clean and match their commit messages.
  - `anvil/training/rl.py` (`ed38a10`): trajectory-averaged loss and `soft_target_kl` denominator (`traj_soft_n`) remain exact even under `forward_segments` OOM segment-halving, because `traj_*_n` is computed from the full trajectory before segment slicing.
- **`audit-arms` (`m13-control2..audit-arms`, `03-audit-arms.diff`):**
  - `trunk_grad_norm` uses `allow_unused=True`, so `--alloc-stopgrad-trunk` (`+detach`) will not crash autograd when measuring `gn_alloc` (it will cleanly report `0.0`).
  - `OnlineSurfaceDistill` per-step loss scaling in `rl.py` matches `pg_loss`'s batch-mean scale (`AuxShare` calibrates on per-step raw loss vs `|pg|` per trajectory).
  - `selfplay.py` `_unlink_opt_states` on accept/rollback correctly deletes superseded `opt_state.pt` files while preserving the live accepted one.
