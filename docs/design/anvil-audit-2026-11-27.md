# Anvil Codebase & Architecture Audit (2026-11-27)

**Doc status:** historical · the 11-27 audit of the Python tree and the fork, by a separate session; its fixes were split and landed as `audit-land-now` and `audit-arms` (record, 11-27; [review](../ops/audit-review-2026-11-27.md)); copied to main from branch `anvil-audit-fixes` at `cc0d7d1` on 2026-12-10, text unchanged below this line

*Status as the audit session wrote it: Pass 1 implemented on branch `anvil-audit-fixes` (worktree `.claude/worktrees/audit-fixes`, branched from `main` at `2670d2a`; Pass 1 code commit `986d4c8`).*

**Companion Forge branch & doc:** `forge` repo branch `anvil-audit-fixes` (worktree `../forge-audit-fixes`, branched from `master` at `68168fb214`; Stage A code commit `a60b3e1ea2`, doc `docs/Development/anvil-audit-2026-11-27.md`). Both branches track the coordinated Python + Java fixes from this audit.

**Implementation status (as of 2026-11-27):**
- **Pass 1 (DONE on `anvil-audit-fixes`):** Python Tier 0 + Tier 1 + online surface distillation (`986d4c8`) and Forge Stage A (`a60b3e1ea2`, including additive `"x": 1` option emission pulled forward from Stage B).
  - **Verification:** Python lightweight CPU `pytest` suite passes (**116 passed**, including new unit tests in `tests/test_audit_pass1.py`). Forge `mvn test` (`CopierStateTest`, `McRolloutBridgeIsolationTest`, `GrpcBridgeSeqTest`, etc.) is **pending** until the live `m13-nosearch` run finishes.
- **Pass 2 (OPEN):** Python Tier 2 + Forge Stage B (v2 observation-schema & architecture boundary bundle) and Tier 3 documentation/standing-rules cleanup (`docs/standing-rules.md`, `docs/style-guide.md`, `CLAUDE.md`).

**Verdict:** Several concrete, high-impact bugs on the Python RL hot path — most notably unconditional `x_head` noise eating ~32–49% of policy entropy, an unloaded ability table leaving `cand_abil_proj` and stack text projections identically zero, six served heads frozen on a drifting trunk, and unweighted `alloc_head` training driving threshold collapse — explain much of the current training plateau and value-head ceiling. Most Python RL/eval fixes are zero-boundary and should land before running `m13-soft` or further dose ladders, while representation, state-completeness, and trunk changes should be bundled into one clean v2 boundary event.

---

## 1. Prioritized Fix Plan

### Tier 0 — Zero-boundary Python bugs *(DONE in `986d4c8`)*

These require **no fork bump, no schema change, and no checkpoint incompatibility**.

1. **DONE — Mask `x_head` out of non-X casts in sampling and RL.**
   - **Where:** `anvil/bridge/featurize.py` (`option_has_x`, `aux["cand_has_x"]`), `anvil/policy/sampling.py` (`mu_record`), `anvil/bridge/server.py` (`_castplan`), `anvil/training/search_join.py` (`acted_override`), `anvil/training/rl.py` (`apply_mu_labels`).
   - **Bug:** Only 0.86% of casts (10 / 1,159 in 20 games of `m13-control-i064`) have an `X` cost, yet `x_head` is unconditionally sampled and added to `composite_logp` and `composite_entropy` on every cast (`c > 0`).
   - **Measured impact (100k `mu.jsonl` windows):**
     - `ent[x]` is **48.5%** of total entropy at `big-run/iter-000`, **35.8%** at `m13-control/iter-000` (mean `|lp_x| = 0.5238` vs `|lp_choice| = 0.0967`, max `11.26` nats), and **31.5%** at `m13-control/iter-064`.
     - Corrupts V-trace importance ratios $\rho_t$, trace cuts $c_t$, and `kl_mu` drift guards; injects random-walk REINFORCE gradients into the shared trunk (`x_head.0.weight` drifted 8.55% relative L2 during `big-run`); and lets `--ent-floor 0.08` be satisfied by junk `x_head` entropy while real decision heads collapse.
   - **Implemented fix:** `option_has_x(opt)` reads Forge's additive `"x": 1` flag (from Stage A `Obs.java`) with a cost-prefix `{X}` / `"Pay X "` fallback for legacy stores. `mu_record` omits `"x"`/`lp["x"]`/`ent["x"]` and `_castplan` leaves `has_x = False` on non-X casts; `acted_override` preserves `"x"` absence; `apply_mu_labels` leaves `x_val = -1` (exact zero log-prob and entropy) while still accepting legacy `mu.jsonl` rows that recorded `"x"` so the tripwire remains backward-compatible.

2. **DONE — Load the ability table in `rl.py`.**
   - **Where:** `anvil/training/rl.py` (`--abilities`, `RlTrajectories`), `anvil/training/selfplay.py` (`abilities_arg`).
   - **Bug:** `Featurizer` was instantiated with `abilities=None` and `net.set_ability_table(...)` was never called during RL.
   - **Measured impact (checkpoints `m12-build4-e1a-tgt`, `big-run/iter-405`, `m13-control/iter-064`):** `cand_abil_proj.weight`, `cand_abil_proj.bias`, and `assemble.stack_{host,tgt,state}_proj.weight[:, :2560]` were exact **`0.000000`** (only the trailing `ctrl`/`pos`/`seat` columns received gradients). Zero-init `load_compat` silently masked this failure.
   - **Implemented fix:** Added `--abilities` to `rl.py` (defaulting to checkpoint config `abilities`), loading `AbilityCache` into `net`, `ref`, `critic`, and `Featurizer`, and wired `selfplay.py` (`abilities_arg`) to extract `--abilities` automatically from `--server-args`.

3. **DONE — Fix `yield_clock` handling in evaluation scripts.**
   - **Where:** `scripts/h2h_read.py` (`game_score`, `score`), `scripts/arms_report.py` (`aggregate`); producer in `anvil/bridge/harness/orchestrator.py` (L48–71, L925–932).
   - **Bug:** `void_yield_draws()` writes `status = "yield_clock"` to `games.jsonl` so voided GPU-yield timeouts are excluded (ADR-0135 addendum: *"no report counts it as a draw"*). However:
     - `h2h_read.py:game_score()` only returned `None` for `status.startswith("crash")`, scoring `yield_clock` as a **0.5 draw**.
     - `arms_report.py:aggregate()` incremented `bridged_games += 1` unconditionally for every row, counting `yield_clock` as a **loss against the model**.
   - **Implemented fix:** Both `h2h_read.py` and `arms_report.py` now void `status == "yield_clock"` before scoring/denominators and track it separately under `yield_voided`.

4. **DONE — Fix `atk_tgt` mask leaving player 0 (`SELF`) unmasked.**
   - **Where:** `anvil/policy/model.py` (`_combat_outputs`, L773–785), `anvil/training/rl.py` (`atk_tgt_illegal`, L668–677).
   - **Implemented fix:** Masked player column `0` (`SELF` in self-first player rows) in `atk_tgt_logits` when `ATK_TGT_MASK and "atk_tgt_ok" in batch`, and added the matching `t == n_ent` guard in `rl.py:game_trajectories`.

5. **DONE — Fix `alloc_head` selection bias and trunk gradient leak.**
   - **Where:** `anvil/training/rl.py` (`RlTrajectories.__iter__`, Pass B `alloc_term`), `anvil/policy/model.py` (`forward`, L881).
   - **Bug:** `alloc_fields` computed importance weights (`10.0` for floor-admitted windows vs `1.0` for head-admitted windows) and used them in `derive_tau`, but dropped them before `seg` — so `alloc_term` ran **unweighted BCE on a 10:1 selection-biased sample**. In `m13-control`, `tau` plunged `0.029 → 0.0078` and `windows_share` jumped `29% → 62%` by `iter-064`. Additionally, `alloc_head` did not `.detach()` `state`, leaking allocation-BCE gradients into the policy trunk.
   - **Implemented fix:** Attached `alloc_weight` per segment in `RlTrajectories`, applied importance-weighted trajectory-averaged BCE for `alloc_term`, and detached `state` (`self.alloc_head(state.detach())`) in `model.py:forward()`.

6. **DONE — Fix `_surface_decode` double temperature application.**
   - **Where:** `anvil/policy/model.py` (`_surface_decode`, L525–532). *(Earlier draft listed `surfaces.py`; the sampling code lives in `model.py`.)*
   - **Implemented fix:** Removed the redundant `/ temperature` before adding `make_noise`'s already temperature-scaled Gumbel noise, matching `cat_pick` and `tgt` (`pick = (lgf + noise[:, t]).argmax(-1)`, `lp = log_softmax(lgf / temperature, dim=-1)`).

---

### Tier 1 — RL & training-loop fixes *(DONE in `986d4c8`)*

1. **DONE — Stop discarding `AdamW` state every iteration.**
   - **Where:** `anvil/training/rl.py` (`load_opt_state_compat`, `--opt-state`, `opt_state.pt`), `anvil/training/selfplay.py` (`--no-opt-state`, `state["opt_state"]`).
   - **Issue:** Each iteration runs only ~350 optimizer steps with $\beta_2 = 0.999$, then threw away first and second moments. Effective step sizes spent the entire iteration in cold-start bias correction.
   - **Implemented fix:** `rl.py` saves `opt_state.pt` beside `last.pt` and restores compatible AdamW moment buffers via `--opt-state` while preserving newly configured per-group LRs/weight decay (falling back cleanly on param-group mismatch). `selfplay.py` carries `opt_state.pt` across accepted iterations and clears it on `--guard-action rollback`.

2. **DONE — Remove `--penalty 0.02` from the recipe of record.**
   - **Where:** `scripts/m13_arms.sh` (L66).
   - **Implemented fix:** Set `--penalty 0` in `m13_arms.sh` (consistent with ADR-0062/0072).

3. **DONE — Give every served head an explicit training owner (`surf_*` online distillation; `mull_tuck` verified on `tgt_*`).**
   - **Where:** `anvil/training/surface_distill.py` (`HeaderIndex`, `sub_row_groups`, `OnlineSurfaceDistill`), `anvil/training/rl.py` (`--surf-distill-*`), `anvil/training/selfplay.py`, `scripts/m13_arms.sh`.
   - **Issue:** `surf_*` heads (`surf_query`, `surf_key`, `abil_proj`, etc.) are served live by `bridge/server.py` yet were **byte-for-byte frozen since `m12-build4`** while trunk layers drifted 2.4%–3.5% relative L2 (6–8× the ~0.4% drift that broke `value_head` in ADR-0118). Meanwhile `-searchactkinds entity_one,entity_set,mode` paid search compute on surfaces that `rl.py` threw away. *(Note: `mull_tuck` is served by `tgt_*`, which already trains on every cast window.)*
   - **Implemented fix:** Wired `OnlineSurfaceDistill` into `rl.py` (`--surf-distill-frac`, `AuxShare("surf_distill", ...)`, `surf_distill_share` guard in `selfplay.py`, `--surf-distill-frac 0.05 --surf-distill-carry-w` on searched arms in `m13_arms.sh`). Also fixed two latent bugs in `surface_distill.py` discovered during testing:
     1. `sub_row_groups()` checked `ln.startswith('{"ev":"search"')`, silently skipping 100% of rows in ingested `search.jsonl` files written by Python's `json.dumps()` (which inserts a space: `{"ev": "search"`).
     2. `HeaderIndex` only scanned raw harness `obs.idx.jsonl` files; extended it to also read headers lazily from ingested `TrajectoryStore`s (`manifest.json` + `index.jsonl` + `obs-*.zst`).

4. **DONE (aggregation + telemetry) / OPEN (V-trace & seat-mix review) — Loss aggregation, active-path telemetry, and seat-weighting:**
   - **DONE — Per-trajectory averaging:** `distill`, `alloc`, and `soft` terms in `rl.py` Pass B now normalize by trajectory-wide valid count/weight across all segments, eliminating segment-count inflation on long games.
   - **DONE — Per-head entropy & active-path gradient telemetry:** Added `composite_entropy_parts()` (`ent_choice`, `ent_tgt`, `ent_x`, `ent_bool`, `ent_num`, `ent_atk`, `ent_cnt`, `ent_atgt`, `ent_blk`) and zero-cost post-backward `path_grad_norms()` (`gn_path_{cand_abil,stack,surf,alloc,x,tgt,value,trunk}`) in `rl.py` (`metrics.jsonl`).
   - **OPEN (post-Pass-1 observation):** Re-measure `acted_rho` and V-trace truncation after removing `x_head` log-prob noise; make trajectory seat-weighting (66.7% self-play / 26.7% heur / 6.7% MC) explicit in config/logging if needed.

---

### Tier 2 — v2 Architecture & Observation-Schema Boundary Bundle

Keep the **entity-token + pointer-head transformer** architecture (do **not** dump raw serialized game text into an LLM-style encoder), and bundle all representation and structural upgrades into **one clean v2 boundary event**:

1. **Complete structured state in `transform.py` / `tokens.py` + `Obs.java`:**
   - **Entity counters (`ent["cnt"]`):** Currently dropped despite appearing 13,479 times in 20 games (`LOYALTY`, `LORE`, `CHARGE`, `DEPLETION`, keyword counters, +1/+1 vs -1/-1). Encode top counter types explicitly + overflow summary.
   - **Player counters (`player["cnt"]`):** Poison, energy, experience, commander tax/damage.
   - **Colored mana pool (`player["mana"]`):** Keep W/U/B/R/G/C breakdown instead of summing into one scalar.
   - **Live granted keywords from Forge (`Obs.java`):** Emit current dynamic keywords on permanents/tokens (flying, lifelink, trample, deathtouch, hexproof, indestructible, etc.) so keyworded tokens and dynamically buffed creatures are distinguishable from vanilla tokens.
   - **Own remaining library:** Expose multiset/bag summary of remaining library cards (known information in MTG when decklist is known) for outs, land density, and tutor planning.
   - **Fix `hist[..., 2]` host row:** Currently computed in `transform.py` and then dropped (`unused v0`).

2. **Pair-relation attention biases (graph structure):**
   - Replace 1-bit boolean collapses of `att` / `attp` / `atk` / `blk` (and stack/history host links) with learned pair-relation attention biases in the transformer self-attention layers so the network directly sees *who* is blocking *whom*, *what* is attached to *what*, and *which* permanent owns *which* stack entry.

3. **Core network & head upgrades:**
   - **Learned `zone` and `phase` embeddings** (replacing raw normalized scalars `zone/8`, `phase/10`).
   - **Final `LayerNorm`** on the pre-LN transformer trunk.
   - **Condition target decoder and `x_head` on the chosen SA embedding** (`model.py` L822–825, L959–961 currently gather only host `ent_out`, leaving them blind to which ability on a multi-ability host was chosen).
   - **Dedicated separate value trunk:** Decouple value representation capacity from the policy trunk's tiny LR (`3e-6`) and drift constraints so value accuracy (currently ~0.33 contested Spearman, Ante ×1.04) can scale freely for both search leaf quality and Ante variance reduction.

4. **Structural & code hygiene:**
   - Remove dead `sched_*` carry plumbing still executing on every serve and training pass.
   - Remove `git -C ../forge` subprocess call in `anvil/training/train.py:build_net` when `cards.feats` is already stored in the checkpoint.
   - Split monolithic `anvil/training/rl.py` (2,887 lines) and `anvil/training/selfplay.py` (3,549 lines) into focused modules.

---

### Tier 3 — Arm Continuation & Documentation / Process Cleanup

#### Running M13 arms
- **Let `m13-nosearch` finish** (at iter 98 / ~45.5 of 84 loop hours as of 2026-11-27 15:19; ~38h remaining) and read it against `m13-control` (after applying the `yield_clock` fix to `h2h_read.py`/`arms_report.py`). That gives a clean answer on whether search helps under the current recipe.
- **Do not launch `m13-soft` or its 3-day dose ladder yet.** Fix Tier 0 + Tier 1 bugs first so further box time isn't spent optimizing through 35% `x_head` noise, dead ability projections, frozen surface heads, and a drifting allocation head.

#### Documentation & standing-rules rewrite
1. **Prune `docs/standing-rules.md` aggressively** (from ~90 rules / 30 KB down to ~15–20 active, load-bearing invariants; retire milestone-specific scar tissue and retired mechanisms to `standing-rules-retired.md`).
2. **Resolve active contradictions** between `standing-rules.md` and live code/scripts (`--penalty 0.02` vs ADR-0062/0072; `surf_*` excluded from RL vs ADR-0109; ability table rule vs `rl.py`; dead `sched_*` carry rule).
3. **Rescope prematurely fossilized slogans:**
   - M6 *"representation not the bottleneck"* → scope to *"M6 frozen-trunk hand-crafted feature probes"*.
   - ADR-0119 *"separate value trunk not needed"* → scope to *"stop-grad stopped value drift; separate value capacity remains open"*.
4. **Separate refactor parity from architecture upgrades:** Keep strict byte-identical `load_compat` checks for refactors/engine fixes, not as default architecture dogma (which hid zero-init dead paths).
5. **Scope "game-agnostic schema" (`CLAUDE.md` L68)** to the storage/orchestration envelope (`trajectories.py`, `runs.py`, `orchestrator.py`), allowing clean first-class MTG representations in `anvil/encoder/` and `anvil/policy/`.
6. **Trim `docs/style-guide.md`:** Keep the 3-kind taxonomy (State / Record / Reference) and *"lead with verdict + uncertainty/N"*; drop sentence-level punctuation/parenthetical/capitalization micro-rules so sessions optimize for ML correctness rather than prose compliance.
7. **Add two missing ML sanity invariants:**
   - *Active-path smoke check:* Every training change runs a 1-iteration smoke verifying non-zero grad norms / weight deltas for every expected input and head, plus a per-head entropy/KL/log-prob breakdown.
   - *No unowned served heads:* Every head invoked by `bridge/server.py` has an explicit training owner in the loop (RL, online distill, or explicitly frozen on a detached/separate trunk).

---

## 2. Forge Fork (`../forge`) Audit

*(Full Forge-side implementation plan and test notes live on the matching Forge branch `anvil-audit-fixes` at `../forge-audit-fixes/docs/Development/anvil-audit-2026-11-27.md`.)*

Audited against upstream merge commit `2d8fef80a0` (fork tip `68168fb214`, 94 files changed, +23,405 / −74 lines), focusing on `forge/ai/anvil/*`, `GrpcBridge`, `AnvilRun`, and upstream `GameCopier` / `FlatMonteCarloPicker` / `GameSimulator` touchpoints.

### Critical & High-Impact Forge Findings

1. **CRITICAL — Monte Carlo opponent rollouts hijack the live `GrpcBridge` (solves ADR-0135 open item #5 + reveals broken MC rollouts).**
   - **Where:** `../forge/forge-ai/src/main/java/forge/ai/anvil/AnvilLobbyPlayer.java` (L13–28), `forge/ai/simulation/GameCopier.java` (L276–285), `forge/ai/simulation/GameSimulator.java` (L113–129), `forge-gui-desktop/src/main/java/forge/anvil/GrpcBridge.java` (L163), `forge/ai/anvil/Census.java` (L159).
   - **Bug:** `AnvilLobbyPlayer` extends `LobbyPlayerAi`. When the Monte Carlo opponent (`-mc on`) runs `FlatMonteCarloPicker.rollout()` → `GameSimulator.forRollout()` → `GameCopier.clonePlayer()`, `clonePlayer()` sees `lp instanceof LobbyPlayerAi == true` and keeps `AnvilLobbyPlayer` (with its live `GrpcBridge` and `bridgedTags`) on the simulated Anvil seat inside the MC copy (`simGame`). `GameSimulator.playByHeuristics()` disables `useSimulation` on `AiController`, but does **not** detach `PlayerControllerAnvil` from the bridge. Because `simGame` never starts an `Obs` session:
     - Priority (`chooseSpellAbilityToPlay`) and combat (`declareAttackers` / `declareBlockers`) send `Obs.lastDecForBridge(simGame) == null` to the live gRPC server; `server.py` falls back and `GrpcBridge` returns **`PASS` / empty `AttackMap` / empty `BlockMap`**.
     - Surfaces (`target`, `order`, `entity_one`, `entity_set`, `damage`) and scalar callbacks go through `GrpcBridge.roundTrip()`, which calls the **zero-arg `Obs.lastDecForBridge()`** — borrowing the **mainline's stale last observation** (e.g., `chooseSpellAbilityToPlay`, `chooseOptionalCosts`, `declareAttackers`) and sending it under a surface tag. That produces the exact `ValueError('surface chooseSpellAbilityToPlay: nothing to decide')` errors logged in ADR-0135 item #5.
     - `Census.rec()` only tags `copy:true` when `SearchDirective.isCopy(g)` is true (not `g.isSimulationCopy()`), so MC rollout callbacks also leak unmarked into `census.jsonl`.
   - **Measured impact (`data/training/m13-control/iter-000/mu.jsonl.counts.json` & `server.log`, where only 48 of 480 games had an MC opponent):**
     - **33,503 bogus gRPC fallbacks in one iteration:** `22,650` `mtg.priority`, `7,724` `mtg.attack`, `2,347` `mtg.block`, plus `782` `MODEL ERROR` surface asks (`263` order, `262` target, `173` entity_one, `54` entity_set, `30` damage).
     - Inside its own rollouts against Anvil, the MC opponent is simulating against a **lobotomized Anvil that passes every priority window and never attacks or blocks** — handicapping the MC opponent in every `--mc-frac 0.1` game and in the 5,000-game MC benchmark reads, while adding ~700 wasted gRPC round-trips per MC game.
   - **Fix:**
     - Never bridge a Forge-internal simulation copy: in `AnvilLobbyPlayer.createIngamePlayer` / `PlayerControllerAnvil.bridged`, return pure heuristic `PlayerControllerAi` (no bridge, no census) whenever `game.isSimulationCopy()` and Anvil did not open a wire/search session for it (`!Obs.isLogging(game)` and `SearchDirective.directive(game) == null`).
     - In `Census.rec()`, ignore Forge-internal simulation copies (`g.isSimulationCopy() && !SearchDirective.isCopy(g)`).
     - In `GrpcBridge.roundTrip()`, eliminate the zero-arg `Obs.lastDecForBridge()` call and always pass the per-`Game` observation so a non-logging game can never borrow another game's observation.

2. **HIGH — `ObsSnapshot.java` drops 100% of stack-on-stack targets (every counterspell has `"tgt": []`).**
   - **Where:** `../forge/forge-ai/src/main/java/forge/ai/anvil/ObsSnapshot.java` (L228–239).
   - **Bug:** Stack-entry target serialization handles `tgt instanceof Card` and `tgt instanceof Player`, but omits `tgt instanceof SpellAbility` (which `Obs.targets()` at `Obs.java` L1243–1252 handles as `{"e": hostId, "stk": 1}`).
   - **Measured impact (30 games of `m13-control-i064`):** **425 / 425 (100.0%)** of `"Counter target ..."` spells on the stack had `"tgt": []`. The model cannot see what any counterspell, Stifle, or spell-redirect on the stack is targeting.
   - **Fix:** Add `else if (tgt instanceof SpellAbility)` emitting `{"e": hostId, "stk": 1}` in `ObsSnapshot.write()`.

3. **HIGH — `ObsSnapshot.java` and `Obs.java` omit core visible MTG state (bundle into v2 schema boundary).**
   - **Where:** `../forge/forge-ai/src/main/java/forge/ai/anvil/ObsSnapshot.java` (L88–116, L247–313), `Obs.java` (L752–763), `CastPlanRealizer.java` (L181–193).
   - **Missing / broken fields:**
     - **DFC back faces & Clones (`identity(c)`, L308–313):** Always emits `c.getPaperCard().getName()` (printed front face) with no `face`/`back` or `copy_name` field. Verified on 30 games of `m13-control-i064`: transformed planeswalker Tamiyo (311 frames) and transformed planeswalker Ajani (181 frames) still serialize as `"Tamiyo, Inquisitive Student"` and `"Ajani, Nacatl Pariah"`, and Clones (`Phantasmal Image`, `Phyrexian Metamorph`) serialize as the Clone's name instead of the copied creature (`c.getName()`).
     - **Commander damage (`players`, L88–116):** `p.getCommanderDamage(cmd)` is never emitted despite Commander's 21-damage instant-loss rule.
     - **Live / granted keywords (`entity`, L247–305):** `c.getKeywords()` is never emitted, making keyworded tokens and dynamically granted keywords (flying, lifelink, trample, deathtouch, hexproof, indestructible, menace, haste, etc.) invisible.
     - **Dynamic card types & extra land plays:** Current types (animated manlands/vehicles, Blood Moon, Oko's Elk) and `p.getMaxLandPlays()` (Exploration/Azusa/Oracle) are absent.
     - **Option `hasX` flag (`Obs.java` L752–763 + `CastPlanRealizer.java` L181–193):** `Obs.decPriority` never emits `"x": 1` on options with X costs (the root historical reason `server.py` / `rl.py` unconditionally sampled `x_head` on every cast). Also `CastPlanRealizer.tryApply` only checks `getTotalMana().countX() > 0` rather than `hasXInAnyCostPart()` (unlike `TargetUnion.java` L141–142).

4. **MEDIUM-HIGH — `Surfaces.playableModes()` perturbs mainline RNG and `AiCardMemory`.**
   - **Where:** `../forge/forge-ai/src/main/java/forge/ai/anvil/Surfaces.java` (L1427–1477).
   - **Bug:** On every served `mtg.surface.mode` decision (`modeGate` defaults `true`), `playableModes()` calls `aic.canPlaySa(sub)` directly on the live game thread without `AnvilOptions.withScratchRng` or `AiCardMemory.snapshotAll/restoreAll`. As commit `15863de0b4` already proved for payment probes, `canPlaySa` draws from `MyRandom` and mutates `AiCardMemory` (causing ~3pp shift on payment) while also mutating `sub` targets and gating the learned policy with heuristic judgment.
   - **Fix:** Wrap `playableModes()` in `quietProbe` (scratch RNG + `AiCardMemory` snapshot/restore + target save/restore), or retire `modeGate` once modes + targets are properly trained/served.

5. **MEDIUM — Search determinization and `-searchleaf next` horizon asymmetry.**
   - **Where:** `../forge/forge-gui-desktop/src/main/java/forge/view/AnvilRun.java` (L2656–2677), `forge/ai/anvil/SearchDirective.java` (L161–184).
   - **Issues:**
     - **Crude determinization:** `AnvilRun.determinize()` pools and reshuffles the opponent's entire hand + library and both libraries, erasing known revealed hand cards (Thoughtseize/Duress/bounce) and known library cards (Scry/Brainstorm/Courser). Upstream Forge's `HiddenInfoShuffler.shuffle()` (`forge/ai/simulation/HiddenInfoShuffler.java` L47–102) already preserves `canBeShownTo(viewer)` slots — Anvil's determinizer should reuse that logic.
     - **`-searchleaf next` horizon asymmetry:** `SearchDirective.window()` stops at the acting seat's next quiescent priority window. In `MAIN1`, casting a spell or playing a land stops *still in `MAIN1`* (able to cast more spells and enter combat), whereas `pass` advances to `BEGIN_COMBAT` (forfeiting `MAIN1` sorcery-speed plays). Revisit leaf horizon (`eot` vs `next`) once the dedicated value trunk is trained.

6. **LOW-MEDIUM — Upstream Forge & `GameCopier` touchpoints worth fixing / tracking.**
   - **Upstream `GameCopier` shallow-reference leak (`GameCopier.java` L339–350):** `otherCard.setCrewedByThisTurn(card.getCrewedByThisTurn())` and `setSaddledByThisTurn(...)` copy original-game collections/cards directly into the copy without remapping through `cardMap` — a copy-to-mainline mutation vector for Vehicles and Mounts.
   - **Upstream `GameCopier` card-copying throughput (`GameCopier.java` L474–490):** `USE_FROM_PAPER_CARD = true` reparses every card from `PaperCard` via `CardFactory.getCard()` on every copy (upstream's own TODO flags this as the dominant cost of `GameCopier`). Optimizing/cloning card templates is a major search-throughput lever.
   - **`CastPlanRealizer.resolveRefs` stack-target ambiguity (`CastPlanRealizer.java` L150–162):** Matches stack targets by `sourceCard.getId()` and takes the first hit (`break`), which cannot distinguish two abilities from the same host card on the stack simultaneously.
   - **`AnvilRun.java` bloat (4,568 lines):** Carries ~2,000+ lines of retired M4–M11 rollout drivers (`RolloutMonitor`, `doForcedRollouts`, `doSeqRollouts`, `doSchedRollouts`, `doChoiceRollouts`, `doCertifyRollouts`, `ScheduleDirective`, `ChoiceDirective`) alongside live search/replay. Pruning or splitting it will reduce maintenance and upstream merge friction.

---

## 3. Recommended Rollout Order

1. **Right now (while `m13-nosearch` finishes):** No changes to `main`. Finish `m13-nosearch` (~38h left) for the clean search-off vs control read (applying the `yield_clock` fix to `h2h_read.py` / `arms_report.py` before reading if any GPU yields occurred).
2. **DONE on `anvil-audit-fixes` (`986d4c8` + Forge `a60b3e1ea2`) — Immediate zero-boundary Python + Forge Stage A pass (merge & test before `m13-soft` or further dose ladders):**
   - Python Tier 0 + Tier 1 implemented and verified with 116 CPU `pytest` tests (`tests/test_audit_pass1.py` + existing suites).
   - Forge Stage A implemented (MC rollout isolation in `PlayerControllerAnvil.bridged()` & `Census.rec()`, explicit per-`Game` observations across `AnvilBridge`/`GrpcBridge`/`TapeBridge`/`PlayerControllerAnvil`/`Surfaces`, guarded `Surfaces.playableModes()`, `GameCopier` crewed/saddled remapping, and additive `"x": 1` emission on X-cost priority options in `Obs.java`). Run `mvn test` and rebuild the Forge jar once `m13-nosearch` finishes. *(Note: fixing the MC rollout bridge bug changes MC opponent strength/behavior, so treat MC reads pre/post fix as distinct.)*
3. **One clean v2 architecture + observation-schema boundary:**
   - Forge `ObsSnapshot` / `Obs` upgrades (stack-on-stack `SpellAbility` targets, DFC face + Clone copy name, commander damage, live granted keywords, dynamic types, `maxLandPlays`, option `hasX` flag, `CastPlanRealizer` `hasXInAnyCostPart`, visibility-aware `HiddenInfoShuffler` determinization).
   - Python Tier 2 upgrades (complete structured state, pair-relation attention biases, `zone`/`phase` embeddings, final LayerNorm, SA-conditioned target/X heads, dedicated separate value trunk, dead `sched_*` removal, `rl.py`/`selfplay.py` split).
4. **Documentation & standing-rules cleanup (Tier 3):** Prune `docs/standing-rules.md` to ~15–20 load-bearing invariants, trim `docs/style-guide.md`, add active-path + head-ownership invariants, and align `CLAUDE.md` / `README.md` with the live recipe.

---

## 4. Follow-Up Review of `docs/ops/audit-review-2026-11-27.md` & Split Branches

Reviewed `docs/ops/audit-review-2026-11-27.md` (on `main`, `f87c921`) and the three split branches (`audit-land-now` `c360e19`, `audit-arms` `9d3fac4`, and Forge `audit-stage-a-split` `3e576a49e7`).

### Agreement with the review & split
- **Supersede `anvil-audit-fixes` with the three split branches.** Splitting behaviour-neutral reporting/telemetry (`audit-land-now`), atomic recipe/model arms (`audit-arms`), and isolated Forge fixes (`audit-stage-a-split`) protects M13's control comparison and avoids bundling boundaries.
- **X-mask fix (`6866f99` + Forge `3e576a49e7`):** The review caught a real bug in `986d4c8` — text-matching `"{X}"` / `"Pay X "` misses X spells whose wire `sa` string omits the cost, which would veto them on the pinned jar. Emitting `"x": 0|1` on every priority option from the shared `CastPlanRealizer.readsX(sa)` predicate and defaulting absent `"x"` to `True` is strictly better.
- **Boundary classification & scope:** Agreed that MC bridge isolation, `playableModes` RNG isolation, and `--penalty 0` are real boundaries (not zero-boundary), that the 0.86% X-cast figure should be re-measured once `"x": 0|1` is live, that Tier 3 rule/style-guide pruning is the user's call, and that Tier 2 observation additions should be ranked by an empirical blind-spot census before bundling.
- **Additional `yield_clock` readers & follow-up ideas:** Covering `baseline_reads.py` and `m13_precon_report.py`, plus the review's routed ideas (dead-parameter census in the battery, server fallback-count guard, jar capability header, old-vs-new MC paired read), are all solid improvements.

### Remaining small gaps / pre-launch refinements on the split branches
1. **`audit-land-now` — `selfplay.py` `_game_stats` & `non-decisive` (`anvil/training/selfplay.py` L1514–1535, L3155–3192):** `_game_stats()` still includes `yield_clock` in `gstats["games"]` and `non_won`. Under heavy GPU yielding, voided games will trigger false `non-decisive` anomaly flags and deflate `live_casts_per_game` toward the `casts_floor` guard. Worth excluding `yield_clock` from `games` and `non_won` (while keeping `yield_voided` / `statuses` visible).
2. **`audit-stage-a-split` (`1c6cb8913a`) — `GameCopier` departed crew/saddle member edge case:** Verified `FCollection.add(null)` (`FCollection.java:346`) returns `false` (so no NPE or `null` entry occurs under `IEntityMap.mapCollection()`). However, `CopiedGameObjectMap` uses strict `find(c)`, which logs `"Couldn't map"` and drops a crew member that died/changed zones (new `Card` instance with the same ID). Switching `GameCopier.java` L340 & L349 to `lenientMap(newGame).mapCollection(...)` (`GameCopier.java:706–739`) maps zone-changed cards by ID and silently skips truly absent cards.
3. **`audit-arms` (`7766253`) — prune previous `opt_state.pt` on accept:** Unlinking the prior accepted iteration's `opt_state.pt` in `selfplay.py` keeps disk usage at a flat ~580 MB instead of ~40–100+ GB per arm.
4. **`audit-arms` (`c86e45a`) — `cand_abil_proj` LR group:** Give `cand_abil_proj` (and optionally the stack text projection slice, e.g., `--abil-lr`) its own LR group per ADR-0069 when testing change 2, since a zero-init projection moves very slowly at `--lr 1e-5`.
5. **`audit-arms` (`23ee8af`) — online surface distillation notes for first arm:**
   - `sd_term.backward()` sends gradients to both `surf_*` and the shared trunk (`trunk` is at `3e-6` and monitored by `gn_surf_distill` / `surf_distill_share`, but note it is not strictly head-only).
   - `OnlineSurfaceDistill` currently pools sub-rows uniformly across all replay stores in `--store` regardless of `--weights`.
   - When launching isolated arms, ensure `m13_arms.sh` toggles only the arm's intended flag(s) rather than bundling `23ee8af` / `9d3fac4` script edits together.

