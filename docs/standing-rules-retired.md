# Standing rules — retired

Rules moved verbatim out of [standing-rules.md](standing-rules.md) when they were
superseded or when the mechanism they govern left the recipe. Each keeps its
original text and ADR link; the retirement line names the date and the reason.
Nothing here is wrong — it is history a scoping session no longer needs in front
of it. A retired rule returns to the active file if its mechanism does.

## Retired 2026-09-23 (the M12 documentation pass) — the M10 generative-planner route

The turn-plan schedule, its emission head, the binding `-forceschedule` execution
regime and the serve-side follow counters were the M10 route, closed NEGATIVE at
[ADR-0096](decisions/ADR-0096-m10-closeout.md); none of that machinery is in the
M12 recipe (search as the behavior policy, [ADR-0101](decisions/ADR-0101-architecture-review-m12-recharter.md)).
The general lessons these rules carry survive in the active file's neighbours
(the dense-aux anchor rule of ADR-0085, the fixed-label-batch rules of
ADR-0087/0088, the day-zero-read staging rule of ADR-0094).

- **Conditioning-surface flip gates read the content channel** (its
  true-zero floor); presence floors are banked and SUBTRACTED, never
  absorbed into absolute bars — v1 absolute thresholds do not transfer
  to surfaces whose tokens perturb attention by presence
  ([ADR-0084](decisions/ADR-0084-m10-probe-preflight.md)).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*
- **A conditioning surface's ceiling funds only the execution regime it
  was measured in** — the M10 ceiling (+13.5pp) was measured under
  binding `-forceschedule` execution and six probes tried to earn it on
  an advisory surface ([ADR-0094](decisions/ADR-0094-m10-reset.md)).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*
- **The degeneracy veto's emission axes (pure-hold, length) read
  FIRST-WINDOW emissions only** — revision emissions (opponent-action /
  end-step re-emits, ~80% of emission rows) are legitimately emptier
  late in the turn; the lumped `sched_len_*` counters mis-read probe5
  as drifting to ~28% hold when its first-window hold stayed ≤ 9%
  (ADR-0091 correction; split by the mu `rev` flag until the counters
  split). Full-support emitter labels (certified arm + the natural
  line's witnessed casts) stand as a DESIGN decision — schedule every
  turn — not as a fix for a measured drift
  ([ADR-0092](decisions/ADR-0092-consumer-coupling.md)).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*
- **Serve-side follow and utilization counters inflate on natural-line
  plans and cannot read consumption** — on windows where the fed plan
  is what the policy would do anyway, fed = closed; a consumption read
  must be schedule-conditioned (fed vs mask-closed, and a legal-
  candidate content swap) on label-shaped inputs
  (`scripts/sched_content_probe.py`; probe6 adjudication,
  [ADR-0093](decisions/ADR-0093-m10-probe6-read.md) addendum).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*
- **An autoregressive emission head with a STOP class decodes
  stop-vs-continue (p_stop vs Σ candidates), never whole-row argmax**
  — a calibrated head makes STOP the plurality class at every slot ≥ 1,
  and argmax collapses emitted length to ~1 (probe4: 52% pure-hold /
  mean 1.0 against labels at 8% / 2.45); invisible at init, unmasked by
  the first real supervision
  ([ADR-0090](decisions/ADR-0090-m10-probe4-read.md)).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*
- **Under binding execution the natural line is not an independent
  witness**: a window is labeled only if the certifier rolled it out,
  and the label is the search-adjudicated best of {the policy's own
  plan, the enumerated arms} — never label an unrolled window with the
  policy's own play (the ADR-0085 self-target in a new coat)
  ([ADR-0094](decisions/ADR-0094-m10-reset.md)).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*
- **A binding execution regime is gated by a DAY-ZERO read of the
  planner against the executor it replaces** — binding pays only where
  the planner is at least the executor's equal at the bound windows
  (the distilled planner read −6.7pp as pinned and −4.5pp binding its
  first slot alone; the damage is monotone in the amount bound)
  ([ADR-0095](decisions/ADR-0095-m10-dayzero-read.md)).
  *Retired 2026-09-23: the M10 planner route's mechanism; not in the M12 recipe.*

## Struck (superseded by a later ADR)

- ~~The search values an option under the heuristic's realization; a policy that learns WHICH option cannot execute it by that alone~~ — **struck 09-19 ([ADR-0114](decisions/ADR-0114-m12-route-b-rescoped-void-rescue.md)): on a network arm the copies realize the forced option through the MODEL's CastPlan** (a copy's seats inherit the mainline's bridged tags; 88,395 of 90,955 void copies on `b4-tgtlab` made exactly one forward call — the forced ask); `heuristicRealize` fires only on the unbridged control arm and behind the off `-vetofallback`. The re-warm's harm (over-generalization into casts the AI refuses, scaling with the dose) stands on the fallback read alone ([ADR-0111](decisions/ADR-0111-m12-build4-opening-targets-surface-site.md) addenda).
  *Moved 2026-09-23: struck 09-19 by ADR-0114 (the text above carries the correction).*

## Retired 2026-11-28 — inactive mechanisms (drills, curation, critic, M9 payment certifier, M10 conditioning/mint, M11 scorer, BC)

Drills are off in the recipe of record, the M9 payment certifier (`CensusRun -certify`) was deleted in M13 Build 1 ([ADR-0132](decisions/ADR-0132-m13-build1-forced-decision-replay.md)), M10's conditioning-surface / mint route and M11's plan-type scorer are closed NEGATIVE, and BC is closed as a strength program. Rules return verbatim if any of these mechanisms re-enter the recipe.

### Curation, drills, and the critic

- **Drill mainlines never enter training ingest.** Curation regenerates from the current checkpoint of record's own losses every cycle, and selection and evalset versions are scoped to the checkpoint era ([ADR-0033](decisions/ADR-0033-m4-closeout.md), [ADR-0031](decisions/ADR-0031-a2-resolution.md)).
- **The migration read gatekeeps cycle pricing** (`scripts/migration_read.py`, [ADR-0037](decisions/ADR-0037-m5-closeout.md)).
- **Critic ordering is not evidence in loss-adjacent populations.** Ranking comes from rollouts ([ADR-0036](decisions/ADR-0036-d3-critic-calibration.md)); critic-classified fractions are instrument-limited ([ADR-0037](decisions/ADR-0037-m5-closeout.md)).
- **Isotonic maps are era-scoped assets.** The value-audit label set grows with every map and sweep ([ADR-0036](decisions/ADR-0036-d3-critic-calibration.md)).
- **Probe on `[STATE]`, never the trained head.** Inner-validation pools are pinned ([ADR-0050](decisions/ADR-0050-m6-closeout.md)).
- Mid-campaign checkpoints **sweep the two leading Ns** ([ADR-0050](decisions/ADR-0050-m6-closeout.md)).
- Check whether candidate curation stock is **gate-seeded** before using it: `m9-rebaselinearm` shares `final_read.py`'s seed base ([ADR-0068](decisions/ADR-0068-m9-boundary-bundle.md)).
- **Curriculum composition (the behind/ahead balance) is a first-class lever** ([ADR-0033](decisions/ADR-0033-m4-closeout.md)).
- **Critic lookahead is not a one-turn labeler; K is the cheap-label dial.** One two-turn rollout out-ranks the critic after one applied option, and the learned pivotality read-out aims certification at no search cost ([ADR-0098](decisions/ADR-0098-build0-critic-lookahead-read.md)).
- **A replay coordinate names the seat's natural pick, its turn, its phase and the seat profiles.** The fork point is that pick's window, continued through the seat's own chooser under the pre-decision RNG, never the first window holding the option and never a re-approval through `canPlaySa`. An opponent-turn or in-response cast reads `never_fired` ([ADR-0117](decisions/ADR-0117-certifier-merge.md)).

### M9 payment certifier, M10 conditioning/mint, M11 scorer, and BC

- A re-certification threshold on a selected population prices **winner's-curse regression**, not only drift ([ADR-0073](decisions/ADR-0073-m9-ceiling-measurement.md)).
- An evalset's **certification horizon is part of its type**. "Certified" never stands unqualified in a strength argument ([ADR-0072](decisions/ADR-0072-d4-control-run-veto-collapse-falsified.md)).
- **Falling reliance with compounding behavior is absorption**, not disuse. Read the flip metric jointly with the behavioral series ([ADR-0076](decisions/ADR-0076-d6-probe-read.md)).
- **Auto-calibration is unsound for a fixed small batch applied every step.** The batch is memorized within steps of calibration, and the share guard is blind to the impulse ([ADR-0087](decisions/ADR-0087-m10-probe2-read.md)).
- **A small fixed label batch is not a substitute for a dense conditioning driver.** Grounded supervision reaches trajectory scale before it can carry a channel ([ADR-0087](decisions/ADR-0087-m10-probe2-read.md)).
- **Fixed label batches apply subsampled** (one k-chunk per step, epoch-shuffled) with a warmup ramp and a carried weight. A memorization tripline on per-step keys guards from first launch: the iteration minimum under 0.25× the raw value at calibration ([ADR-0088](decisions/ADR-0088-grounded-driver.md), [ADR-0090](decisions/ADR-0090-m10-probe4-read.md)).
- **Replaying a model-generated store requires the generating run's trajectory-perturbing flags and its serve config** (checkpoint, sampled, temperature), both from its `run.json`. Parity is witnessed by an obs decision-stream comparison, never argued (`sched_mint.py parity`; [ADR-0088](decisions/ADR-0088-grounded-driver.md)).
- **Stores with overlapping game-index ranges never replay concurrently against one carry-stateful server.** The serve carry is keyed (game, seat), so phase by store until the carry is channel-keyed ([ADR-0088](decisions/ADR-0088-grounded-driver.md) addendum).
- **Every input to the serve path is replay-stable, and the obs seq is a serve input.** Machinery that adds or removes obs records relative to generation shifts the policy, not just bookkeeping ([ADR-0089](decisions/ADR-0089-mint-replay-integrity.md)).
- An enumerator's **unit of exclusivity is the unit the executor consumes** ([ADR-0066](decisions/ADR-0066-certify-salvage-host-exclusivity.md)). A certified "best" over rolled-out arms is a class statement, and a consumer collapsing it to one index shows the collapse is behavior-neutral ([ADR-0082](decisions/ADR-0082-payment-evalset-repair.md)).
- **BC is finished as a strength program** ([ADR-0012](decisions/ADR-0012-d2-d3-closeout.md)).
- **Plan-type (composite) option quality is not regressible from the pre-action state at harvest scale.** A future plan-type surface shows a within-window ranking above a length prior before a training run funds it ([ADR-0099](decisions/ADR-0099-build1-scorer-kill.md), [ADR-0100](decisions/ADR-0100-m11-closeout.md)).

## Retired 2026-11-28 — consolidated into CLAUDE.md or enforced in code

Still binding, but removed from the active research-rules register to eliminate multi-file duplication and code-spec clutter.

- Battery findings are **exploratory only**. Verdicts stay pre-registered ([run-analysis-protocol](design/run-analysis-protocol.md)). *(Lives in CLAUDE.md and `run-analysis-protocol.md`.)*
- **A format addition edits the vocab row and the feature column and nothing else.** Every asset and checkpoint reads through `transform.globals_layout`, the change lands with the identity test green, and the first data in the format is the boundary event ([ADR-0120](decisions/ADR-0120-constructed-model-row.md)). *(Enforced by identity test and `format-onboarding.md`.)*
- **Engine upgrades are dataset-boundary events.** The behavior-identical exemption is proven empirically (same seeds, identical forkcheck trace hashes), never argued; `forkcheck` at the BC certification checkpoint is the bump gate ([ADR-0025](decisions/ADR-0025-d4-rebase-closeout.md)). *(Lives in CLAUDE.md.)*
- **Every pre-boundary number is old-scale.** Never compare winrates across eras, and compare generation times across eras only at identical chunking ([ADR-0025](decisions/ADR-0025-d4-rebase-closeout.md), [ADR-0033](decisions/ADR-0033-m4-closeout.md)). *(Lives in CLAUDE.md.)*
- **`sa_vocab` is pinned and never regenerated in place** ([ADR-0012](decisions/ADR-0012-d2-d3-closeout.md)). Obs schema eras never mix; the reader gate is strict ([ADR-0068](decisions/ADR-0068-m9-boundary-bundle.md)). *(Enforced by the store reader.)*
- Milestone close includes the **stale-data deletion pass**; its steps and its unconditional keeps are in CLAUDE.md's session wrap-up checklist. *(Pointer to CLAUDE.md.)*
- Standing hazards: the playable build shares Forge's user deck store with research (`launch --pool` hash-gates it). **Never check out `playable` in the research worktree.** Pool selection rides `data/pool/CURRENT`, never mtime. *(Lives in CLAUDE.md; hash-gate and `CURRENT` enforced in code.)*
- **Every detached run launches through `uv run python -m anvil.runs launch --name <run> --dir <dir> --launched-by '<name> [<ref>]' -- <cmd>`.** Its coverage line is the only coverage a session claims, and chains whose arms write elsewhere add `--watch`. The launching session owns the close and arms its own background wait. A relayed event for a run you did not launch is informational: read the state file's `launched_by` and `git log -3` before writing, one record per event ([ADR-0107](decisions/ADR-0107-run-launcher-and-checkin.md) and addenda). *(Lives in CLAUDE.md and `docs/ops/run-checkin.md`.)*
- **A trainer's join reports its match rate before its first fit** ([ADR-0111](decisions/ADR-0111-m12-build4-opening-targets-surface-site.md)). *(Enforced in code.)*
- **Every deferral is routed by name** at the next scoping session and the closeout ADR: scheduled, or re-deferred with a recorded reason, never silently lost ([ADR-0077](decisions/ADR-0077-m9-closeout.md)). *(Lives in CLAUDE.md.)*
- Content breadth scales in set-sized dataset-boundary chunks after core features, recipe first ([ADR-0018](decisions/ADR-0018-ruleset-scope-clarification.md)). *(Lives in CLAUDE.md.)*
- **A calibrated timing launches with `--quiet-box`.** It starts only on an idle box, and other launches and the pre-push hook wait for it ([ADR-0107](decisions/ADR-0107-run-launcher-and-checkin.md), 11-18 addendum). *(Lives in CLAUDE.md; enforced by launcher and pre-push hook.)*
- **A deliberate stop is `anvil.runs pause`, a return `relaunch`, and a long run launches with `--resume-on-gone`.** A job idle on purpose heartbeats the run dir, so the stall alarm and the failed push stay for what went wrong ([ADR-0107](decisions/ADR-0107-run-launcher-and-checkin.md) addendum). *(Lives in CLAUDE.md and `docs/ops/run-checkin.md`.)*
- **An allocation gate's ask is a server ask on the value wire, declined without a fit record.** No default rate is baked into the engine, and an unfitted head never allocates: the worker searches at its uniform rate ([ADR-0112](decisions/ADR-0112-m12-build4-allocation-head-served.md)). *(Enforced in code; general fit-record rule kept in active file.)*
- **An acted window's training record is the search's, merged from the engine's two records**: the full option set, the acted candidate as the choice, the search's mass on it as the behavior probability. A window whose record cannot be built is dropped, never trained under the policy's own mu ([ADR-0113](decisions/ADR-0113-m12-loop-wiring.md)). *(Enforced in `search_join.py`.)*
- **Drift guards and the mu tripwire read un-acted windows only** on a searched store. The acted windows' fraction, ratio and KL are their own telemetry series ([ADR-0113](decisions/ADR-0113-m12-loop-wiring.md)). *(Enforced in `rl.py`.)*
- **The trainer reconstructs every serve-side carry the server activates for the serving checkpoint**; the driver probes the checkpoint (`--sched-carry auto`). The sampled serve path is smoked whenever a serve tag or carry lands ([ADR-0113](decisions/ADR-0113-m12-loop-wiring.md) addendum). *(The carry half is enforced: `selfplay.py --sched-carry auto` is the default. The smoke half stays in the active file, reworded, until the loop's first-iteration gate is on main.)*

## Retired 2026-12-10 (the M13 documentation pass) — enforced in code

One rule leaves. No other rule's mechanism left the recipe of record at M13's close: [ADR-0139](decisions/ADR-0139-m13-closeout.md) keeps that recipe as the reference and marks it not attributed, so the search, allocation and value-anchor rules stay active until v2's charter writes its own recipe.

- **A change to the serve path (a tag, a carry, the batcher, sampling, a checkpoint's lineage) is smoked on a sampled server before a loop**: 16 games, then `rl.py --max-traj`, read for `tripwire_viol` and the server's fallbacks. The loop's first-iteration gate (`selfplay.py --first-iter-gate`) replaces the habit once it is on main ([ADR-0113](decisions/ADR-0113-m12-loop-wiring.md) addendum). *(Enforced in code: `selfplay.py --first-iter-gate` is on `main` and on by default. It halts a launch whose first iteration shows a server fallback or more than ten tripwire violations; the [quickstart](design/quickstart-custom-pool.md), section 7, describes it. A serve-path change that no loop exercises still wants the smoke by hand.)*
