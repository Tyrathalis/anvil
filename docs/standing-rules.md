# Standing rules

One line per rule, grouped by when you need it, each linked to the ADR that gave rise to it. **Read the relevant section before designing any run, gate, instrument, or fork change.** (The seven design invariants and session/launcher conventions live in [CLAUDE.md](../CLAUDE.md); this file is the operational research layer under them.)

Maintenance: when an ADR births a rule, add it here in the same commit batch; when a rule is superseded, enforced in code, or its mechanism leaves the recipe, move it verbatim to [standing-rules-retired.md](standing-rules-retired.md) with the date and reason — never silently delete. Keep each rule to one or two lines (the rule and at most one clause of why); numbers and narrative stay in the ADR.

## Gates, reads, and statistics

- Gate a capability on a **discrimination statistic**, never an accuracy count. A sub-population with zero correct at day zero is a gate defect ([ADR-0069](decisions/ADR-0069-d4-read-adjudication.md)).
- **Measure before building or scaling:** measure the ceiling, label reliability (split-half or test-retest), and a small-scale learnability read (~10³ windows above a trivial prior) before funding a learner, mint, or scale-up ([ADR-0073](decisions/ADR-0073-m9-ceiling-measurement.md), [ADR-0096](decisions/ADR-0096-m10-closeout.md), [ADR-0100](decisions/ADR-0100-m11-closeout.md)).
- **Per-window value and gate-scale value are distinct claims.** A ceiling statement carries both ([ADR-0073](decisions/ADR-0073-m9-ceiling-measurement.md)).
- **Read every pre-registered signal** before closing a verdict. A recipe pin that removes a condition is re-checked against every readout, and a control restores the condition, not the asset ([ADR-0069](decisions/ADR-0069-d4-read-adjudication.md), [ADR-0072](decisions/ADR-0072-d4-control-run-veto-collapse-falsified.md)).
- **A single-seed-set or fixed-subset read at ~1pp / 1.5σ is inconclusive.** Combined paired reads are the standard, and a fresh-seed paired confirmation breaks a marginal t ([ADR-0033](decisions/ADR-0033-m4-closeout.md), [ADR-0037](decisions/ADR-0037-m5-closeout.md), [ADR-0058](decisions/ADR-0058-m7-closeout.md)).
- When a gate goes flat while instruments improve, **audit the signal path before reaching for the next lever** ([ADR-0049](decisions/ADR-0049-flat-cycle-audit.md)).
- **A probe's primary read is a strength read on the funded stratum with the ceiling's own paired instrument.** Competency proxies are exploratory, and a day-zero read decomposes the claim before training is spent ([ADR-0094](decisions/ADR-0094-m10-reset.md)).
- **A read on a training population is cross-fit:** fold by game hash and pool held-out folds at full n ([ADR-0103](decisions/ADR-0103-m12-build1-value-head-and-build3-enumerators.md)).
- **A gate's bars and its instrument share one scale.** Name the read instrument beside the bar when set, and verify it can run every arm before pinning ([ADR-0104](decisions/ADR-0104-m12-build2-acting-rule-and-dayzero-read.md)).
- **An exposure split keyed on one arm's own game is post-treatment when exposure correlates with survival.** Attribution is ablation arms on one reference; a split is exploratory and keyed symmetrically if read at all ([ADR-0105](decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md)).
- **A network arm serves the same tag set as its reference**, or the difference is declared as its own arm ([ADR-0104](decisions/ADR-0104-m12-build2-acting-rule-and-dayzero-read.md), [ADR-0105](decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md) addenda).
- **A head is served only with a fit record in the checkpoint.** An init that is "safe by design" is not a fit, with no exceptions ([ADR-0104](decisions/ADR-0104-m12-build2-acting-rule-and-dayzero-read.md) addendum).
- **Run the pick-vs-leaf read before any arm of a distilled head.** Value deviations out of sample by the pool's own leaf (positives and ties apart); a head whose deviations net ≤ 0 does not serve ([ADR-0105](decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md) addenda).
- **A control for a label-side check contains the labelling seat.** Read the store manifest's bridge and seats before citing a control ([ADR-0122](decisions/ADR-0122-union-target-mask.md) addendum).

## Training-loop design

- **Clips at birth** for engineered aggregates and loss terms ([ADR-0050](decisions/ADR-0050-m6-closeout.md), [ADR-0056](decisions/ADR-0056-run14-seq-divergence.md)).
- Auto-calibrated weights get their invariant **instrumented, guarded, and recalibrated per iteration** ([ADR-0057](decisions/ADR-0057-run15-share-drift.md)).
- **Price a new or rare-window parameter family's learning rate by its gradient density, not its init** ([ADR-0069](decisions/ADR-0069-d4-read-adjudication.md), [ADR-0076](decisions/ADR-0076-d6-probe-read.md)).
- **Every training change verifies nonzero gradient on every expected path, and every served head has a named training owner** ([audit review](ops/audit-review-2026-11-27.md)). Zero-init loaders and drifting trunks silently hide dead paths unless checked.
- A guard-halt relaunch after a **recipe change clears the rejected phase's artifacts** (archive, do not delete). Phase reuse is for crashes, not amendments ([ADR-0076](decisions/ADR-0076-d6-probe-read.md)).
- **Probe first, then shakedown:** a short probe with a pre-registered kill signal precedes promotion scale, and a big run is preceded by a ~10% shakedown of the same loop shape with every flag on to supply the power slope ([ADR-0076](decisions/ADR-0076-d6-probe-read.md), [ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md) addendum).
- **Under auto-payment, probing by veto is optimal play**, because the veto channel is the model's only affordability oracle. Deterrence-family levers are closed ([ADR-0062](decisions/ADR-0062-m8-closeout.md), [ADR-0072](decisions/ADR-0072-d4-control-run-veto-collapse-falsified.md)).
- **A distillation that shapes a subset of windows anchors the rest to the teacher**, or shared heads generalize freely on unshaped windows ([ADR-0111](decisions/ADR-0111-m12-build4-opening-targets-surface-site.md)).
- **A value head trained inside the loop is audited against rollout truth every iteration** (`value_pretrain eval` on the frozen holdout); a head serving as search's leaf is anchored to that truth ([ADR-0118](decisions/ADR-0118-value-head-drift-under-the-loop.md)).
- **An anchor bank is read on its training rows beside its holdout** to detect memorization. Size bank and draw budget under one pass per iteration, and never raise anchor weight to fix a sliding holdout ([ADR-0124](decisions/ADR-0124-anchor-bank-refresh.md)).
- **Adding or removing a loss on a shared trunk re-sizes every other loss's step under AdamW.** Replay one iteration on an existing store to re-match `kl_mu` to the control, and pin `--trunk-lr` and `--value-head-lr` ([ADR-0119](decisions/ADR-0119-value-function-first-before-the-big-run.md) addendum).

## Engine, fork, and data hygiene

- **Verify seat/player conventions end-to-end through the model's row space** with a seat-swap permutation test, and report the model-vs-heuristic self-target sanity row on every read ([ADR-0116](decisions/ADR-0116-player-target-positions.md)).
- **A chance event that voids knowledge the ledger tracks is a stream record from the engine's own event, not an inference** ([ADR-0121](decisions/ADR-0121-shuffle-mark.md)).
- **A served run records its answer tape; check claims about stored games by replaying them** with `scripts/tape_replay.py` (no server, record-by-record comparison) ([ADR-0132](decisions/ADR-0132-m13-build1-forced-decision-replay.md)).
- **A head's candidate set matches the engine's apply-time legal set in serving and learning alike**, proven zero-miss on a corpus before serving. Unenumerable options stay explicitly unmasked, and residual veto classes are counted by name, never absorbed by guards or penalties ([ADR-0102](decisions/ADR-0102-m12-build0-pins.md), [ADR-0122](decisions/ADR-0122-union-target-mask.md), [ADR-0137](decisions/ADR-0137-m13-attack-target-mask.md)).
- **A probe on the game path is game-neutral in RNG and engine memory.** Run every enumeration, legality, or payability probe under `AnvilOptions.withScratchRng` and `quietProbe`, and prove it with a served-vs-withheld read (`scripts/obs_diff.py`) ([ADR-0102](decisions/ADR-0102-m12-build0-pins.md), [ADR-0105](decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md) addenda).
- **Before serving a new surface, verify its hook site with census counts and realize everything the heuristic bundles into that decision** (where a bundle cannot be served, the search copy plays the pair and the leaf judges it) ([ADR-0108](decisions/ADR-0108-m12-build3-closeout.md), [ADR-0111](decisions/ADR-0111-m12-build4-opening-targets-surface-site.md)).
- **Surface coverage closes before a big run, not after.** Audit the engine's decision API against bridged tags and hooks pre-launch ([ADR-0109](decisions/ADR-0109-prelaunch-completeness-audit.md)).
- **Abilities are keyed by static canonical engine text (`ak`, never runtime state or display render), read from one shared table, and extended in place across engine boundaries** (base rows byte-identical; older builds serve the superset via `bridge.server --abilities`) ([ADR-0105](decisions/ADR-0105-m12-build3-decision-surfaces-and-ability-representation.md), [ADR-0111](decisions/ADR-0111-m12-build4-opening-targets-surface-site.md)).
- **A bridged JVM leaks one game graph per game unless `AiCache` is cleared between games**, so chunk recycling is load-bearing ([ADR-0078](decisions/ADR-0078-m10-ceiling-measurement.md)).
- **An engine bump lands as a merge with a pre-merge tag, never a rebase**, so cited fork hashes stay resolvable ([ADR-0110](decisions/ADR-0110-m12-upstream-merge-20260916.md)).
- **Never read a bridge answer field without checking `fallback` first.** Eval runs keep census and obs on, and zero-error validation gates corpus launches ([ADR-0009](decisions/ADR-0009-m1-closeout.md)).
- **Identity gates on served arms run one worker** (bf16 micro-batching flips near-tie argmax); sampled-mainline replay parity is bounded by serving jitter and paired within-run ([ADR-0096](decisions/ADR-0096-m10-closeout.md), [m12 running record](design/m12-running-record.md) 2026-09-14).
- **Readers over fork and trajectory stores stream one game or window at a time and keep floats only.** Big reads and ingests launch under `systemd-run --user --scope -p MemoryMax=…` ([ADR-0098](decisions/ADR-0098-build0-critic-lookahead-read.md)).
- **A horizon calibration's outcome arm runs under an independent roll salt** (`-searchrollsalt`) so common random numbers do not bias agreement optimistically; keep the rate draw unsalted to join per window ([ADR-0106](decisions/ADR-0106-m12-evening5-surface-acting-and-search-shape-reads.md) addendum).

## Search, budgets, and run sizing

- **Compare arms at equal box time (`selfplay.py --wall-hours`, never game count), read as network-alone gain per box-hour.** "No detectable difference" selects the cheaper arm, defined at registration as forward calls per game ([ADR-0106](decisions/ADR-0106-m12-evening5-surface-acting-and-search-shape-reads.md), [ADR-0115](decisions/ADR-0115-m12-shakedown-scoping.md)).
- **Size every run to its effect and measured throughput.** A power statement (games to detect and to produce the target) precedes every launch, priced from measured calibration costs rather than assumed multipliers ([ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md), [ADR-0106](decisions/ADR-0106-m12-evening5-surface-acting-and-search-shape-reads.md)).
- **A long run is segmented by its wall budget, never by chained loops:** one loop, one state file, one replay window, one drift series ([ADR-0123](decisions/ADR-0123-big-run-launch.md)).
- **A search run's load is part of its recipe** (workers × servers pinned under the 24-worker ceiling, one server per 12 workers); paired reads pin the same fleet on both arms ([m12 running record](design/m12-running-record.md) 2026-09-14).
- **Search budgets are in evaluations during training, never wall-clock**, and the model never sees the clock ([ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md)).
- **A search copy is determinized to the acting seat's information set.** Hidden zones are resampled, never carried true, and the sampler is named in provenance ([ADR-0102](decisions/ADR-0102-m12-build0-pins.md)).
- **A run that plays copies reports its leak count (`search_leaks` / `searchLeak`), and a nonzero count is read before the run's numbers** ([ADR-0133](decisions/ADR-0133-m13-search-copies-leak.md)).
- **A gated search keeps a uniform exploration floor.** Pivotality labels are the search's own margins, era-scoped and regenerated per cycle ([ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md)).
- **The search values only what the decoder can plan, so the void class is a coverage bound.** Read it by reason (`vr`) before sizing an arm; close it via on-policy gradient, never offline rescue ([ADR-0114](decisions/ADR-0114-m12-route-b-rescoped-void-rescue.md)).

## Scoping and routing

- **Capabilities over heuristic fallback** (user default): keep or add model capabilities unless dramatically weaker, on the compounding-surface hypothesis.
- **Promote on cleared gate** (user default) unless the run itself is suspect.
- **One decision mechanism per milestone; surfaces attribute through per-tag reads.** Search-acted surfaces under a margin-gated acting rule (with the natural line always in the option set) are exempt and may bundle without per-surface attribution ([ADR-0097](decisions/ADR-0097-m11-charter-adjudication.md), [ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md)).
- **Every store row carries an explicit format id and pool id.** A new format onboards via [format-onboarding.md](design/format-onboarding.md) as one boundary event ([ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md) addendum).
- **Design forks lead with the simpler, more coherent architecture**, price extra data and compute honestly, and stage around the cheapest decisive read (user principle; [ADR-0094](decisions/ADR-0094-m10-reset.md)).
