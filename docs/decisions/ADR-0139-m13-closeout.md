# ADR-0139: M13 closeout — on `iter-405`'s plateau no part of the recipe produced a gain the reads can see; search did not earn its cost; the value track found why a critic's bootstrap is not yet a training signal; v2 follows

- **Date:** 2026-12-10
- **Status:** accepted (the user, 2026-12-10: "Drop it, accept", after answering the six questions at the end; the answers are written beside them)
- **Design-doc anchor:** m13-plan.md (the doc of record, closed by this ADR when accepted); anvil-design-v2 §3e (search as the behavior policy), §4 (the critic), §6 (the loop); [ADR-0127](ADR-0127-m13-charter.md) (the charter), [ADR-0135](ADR-0135-m13-build3-arms.md) (the arms), [ADR-0125](ADR-0125-value-head-track.md) (the value-head track)

## Verdict

**M13 closes with its question answered in the negative for the plateau and unanswered for the climb.** The charter asked what in the recipe of record produces its gain. Three arms of 84 loop hours each from `big-run/iter-405` produced no gain to attribute: the control, the second control and search off all read level with `iter-405` or within about 1.5 points of it. Whether the search helped the big run's earlier climb of +9.46pp is still not separated, and these arms cannot separate it.

Four things are known.

- **The search did not earn its cost in these arms.** Search off does not lose to the control: `m13-nosearch/iter-173` scores 0.5131 ± 0.0039 head to head against `m13-control/iter-064` on 10,000 games. A searched iteration took 1.20 hours against 0.44 for search off (Neon, from the loops' logs).
- **At `iter-405` an iteration's update has no detectable mean in the trunk.** On 7,677 fresh on-policy trajectories the outcome's gradient reads 0.3 standard errors from zero. Early in the big run consecutive 25-iteration steps agreed at cosine +0.164; from iteration 350 they agree at about +0.003. The signal shrank; the noise did not grow.
- **A full-visibility critic ranks positions better and is not yet a training signal.** `m13-critic-2` reads +0.105 ± 0.024 over the served head on contested positions and is calibrated. Its bootstrapped advantage cuts gradient noise more than twenty times and adds a mean that grows as λ falls and is not shown to lie along the outcome's gradient. A consistency target scaled that mean down by a third and left its direction (gate 2). An action-value head fitted on the frozen trunk ranked options no better than the policy (gate 3). Both gates tested a first form only ([review](../ops/neon-gates-review-2026-12-10.md)).
- **A final checkpoint is not a measurement of an arm.** Two closes were first read on a checkpoint 2 to 4 points under its neighbours.

Three things are not known.

- **Whether the search taught during the climb.** No search-off arm exists from a checkpoint that was still improving.
- **Why lookahead still lifts `iter-405`** (+2.32 ± 0.55pp) when with-lookahead reads of the second control's checkpoints were level with their network alone, and whether that lift can be distilled into the network.
- **Whether a critic in a better form can teach.** A critic with no dip after a pass, or an action value with its own state-value term trained on pairs, is untested.

## The done-when clauses

| # | Clause | State |
|---|---|---|
| 1 | The merge is landed and the era bridge is on file | Met ([ADR-0128](ADR-0128-m13-upstream-merge-20261118.md)). |
| 2 | Forced-decision replay has its fidelity read on file | Met: 389 of 420 games replay identically, 26 more agree at every served decision, 5 differ ([ADR-0132](ADR-0132-m13-build1-forced-decision-replay.md)). |
| 3 | The single queue runs in the loop and its paired cell matches | Met: 480 of 480 games identical ([ADR-0134](ADR-0134-m13-build2-one-queue.md)). |
| 4 | Each of the three arms is read head to head against the control on its bar | Met for two of three. Search off and the second control are read ([ADR-0135](ADR-0135-m13-build3-arms.md), addenda 12-05 and 12-07). The soft-target arm was built and smoked and not launched; decision 4 defers it. |
| 5 | A recipe of record is named with the reason for each part, or the ADR says which parts the arms could not separate | The second branch. Search is the one part the arms tested, and it showed no gain at 2.7 times the iteration time. The value anchor, the opponent mix, the Monte Carlo share and the games per update were not varied. Decision 2. |
| 6 | The held-out precon read and the copier's cause are on file | Met ([ADR-0130](ADR-0130-m13-held-out-precon-read.md), [ADR-0131](ADR-0131-m13-copier-cause.md)). |
| 7 | The value-head track's first layer is read on its bar | Not met as written. Layer 1, the truth stream, was not built. Layer 2 opened first and offline (ADR-0125, addendum 12-08): its critic passes bars 1 and 2, fails bar 3, and is level with the served head on bar 4. |
| 8 | The closeout routes the deferred items by name | This ADR, below. |

**The kill conditions.** The era bridge did not trip ([ADR-0128](ADR-0128-m13-upstream-merge-20261118.md), fourth addendum). "Control falls" did not trip as written: the first control's read nearest 84 loop hours was 2.75pp below day zero's 0.5825 ± 0.0247, under one standard error of the difference ([record](../design/m13-running-record.md), 11-25). The soft-target dose ladder was never run, so its condition has no reading. No arm tripped a run guard twice on one row: the three arms' `monitor.jsonl` files hold one guard entry between them, the first control's `kl_mu` 0.062 against 0.06 at iteration 60 (checked at acceptance, 12-10).

## Decisions

1. **M13 closes.** No further arm or probe extension runs inside it. The fresh on-policy set is not extended: resolving its cross at λ = 0.9 needs about six times the games, and no result there changes what is built next.
2. **The recipe of record stays as written and is marked as not attributed.** It is the recipe that produced `iter-405`. The arms give a reason to drop the search on a plateau and no reason for any other part. v2 writes its own recipe; this one is the reference it is compared with.
3. **The checkpoint of record is unchanged** (`m13-nosearch/avg-169-173`; the user left the promotion alone on 12-09). Its fragility is on file (ADR-0135, addendum 12-07 afternoon). Any use as a teacher or warm start reads it on fresh seeds first.
4. **The soft-target arm is deferred by name, and its question moves to the lookahead-distillation pilot.** The arm distils a search that these arms did not learn from. The pilot asks the same question more directly: does the +2.32pp that lookahead adds to `iter-405` distil into the network alone?
5. **ADR-0125 stays proposed and its layers are re-routed.** Layer 2's critic is kept as a diagnostic and as one of v2's three training sources (the user, 12-10). Layer 1's fork machinery goes with the engine source. Layer 3, the masked student, is unscheduled.
6. **The next milestone is the v2 boundary, and it is not chartered here.** Its direction is the user's (12-09, 12-10; [sketch](../design/v2-value-architecture-sketch.md)): a simpler model that answers every engine decision unless control is handed over in writing; one training signal at a time from three swappable sources; a next-event head left out with its storage made ready. Three pieces of work come before the charter is drafted, in this order: the decision-surface audit's full pass with a traffic count; a Python-only pilot that a unified option scorer matches `iter-405`; the lookahead-distillation pilot.
7. **The package pins lift at acceptance** (kernel, NVIDIA driver, JDK, system Python), since the last arm is closed. The box is updated and the forkcheck re-run before the next calibrated timing.
8. **The documentation pass and the stale-data pass run at acceptance**, per the wrap-up checklist. Deletions wait on the user's sign-off of the kill list.

## Routing by name

**To the v2 pre-charter work (decision 6):**

| Item | Source | Note |
|---|---|---|
| The audit's 12 open items; a traffic count of the about 53 heuristic-answered callbacks and the no-callback cost choices, on pool decks and held-out precons | [audit](../ops/decision-surface-audit-2026-12-09.md) | The user, 12-09: a thorough look before the v2 structure is signed off. |
| How often each input cut binds (history 8, stack 8, targets 4, sets 12, X classes 18, payment sets 8) | sketch, "Inputs that are cut or compressed" | With the traffic count. |
| `cand_abil_proj` is zero in `iter-405`; why it never updated | Neon, 12-10; confirmed | Traced before the equivalence pilot, which would otherwise copy a model that never read ability text at the pointer. |
| Whether M13's generation ran with the heuristic's mode gate on | Neon, 12-10; scripts confirmed, manifests not read | Settled from the store manifests. |
| One outcome contract for a capped or drawn game across the trainer, the critic's loader and the reads | Neon, 12-09 and 12-10 | It made three false readings this week. |
| The event record between a seat's windows | the user, 12-09 16:40 | Today's stores hold none (Neon, not rechecked). Designed before v2's store format is fixed. |
| The server's decline answered by a random echo; the optional-cost and alternative-cost filters; no decline on optional single picks; forced play-or-draw | audit | v2's bridge contract. |
| The generic target choosers, the untraced callbacks, the late-payability scan, learnable stops, the record of a one-candidate `chooseSingleStaticAbility` ask | plan, routed table | Were with the play-or-draw boundary; v2 is that boundary. |
| The loop config prune; `tuck_filled`, the uncounted model errors, the gradient-norm rows' scale, the mode probe's partial restore | plan, routed table | v2 retrains from a fresh network, so the prune is its model definition. |
| The lookahead-distillation pilot (16 to 18 box hours, Neon's figure) | Neon, three reviews | Picks whether the engine is v2's first source. Its pass and fail lines are written before it launches. |
| The test that picks v2's first training source | the user, 12-10 | Not written. |

**To v2's own scoping, as candidates:**

| Item | Source | Note |
|---|---|---|
| Pool growth by precon era; the trunk-capacity probe; Pin 6's rules and reference opponents | plan; waits on the user | A retrain ladder on a larger pool also leaves the plateau, where the outcome's gradient was strong. |
| Straggler carry-over, then the cap raise | pins 3; plan | Were after the arms. |
| The opponent mix; more learning per game; a Monte Carlo opponent with a network in the model's seat | plan, routed table | Recipe questions for v2's loop. |
| How often a served game differs from itself; a batch-independent serving mode | the user, 11-30 | Under an hour of box time; still not run. |
| The replay's fork point; forcing one named option against another beyond the pair mode; attacks and blocks | plan; ADR-0125 layer 1 | With the engine source. |
| Corrected reruns of gates 2 and 3 (a separate state-value term and a pair loss; a full-weight target without `--cap-as-loss`) | Neon, 12-10 | 3 to 4 GPU hours. Only if the critic source is wanted before the pilot reads. |
| The hidden-card target for both players; the belief sampler; ponder-time search | plan, routed table | With Tutor, and after v2's decision on search. |
| The four-player track | plan | Unchanged: opens by re-measuring the rollout failure rate. |
| A length or compute term in the reward | the user, 11-30 | Unchanged: after carry-over and the cap raise. |

**To the closing documentation pass and housekeeping:**

| Item | Note |
|---|---|
| Unmerged work: `grad-probe`; the two gate branches (`worktree-agent-a3c3bb016dd0f2d54`, `worktree-agent-a4d224b6f54a96fb9`); `audit-arms`; fork branch `fb-pair-outcomes` | All merge (the user, 12-10). The four Anvil branches merge to `main` with the suite run. The fork branch moves the research pin, so it merges with a `forkcheck` proof under ADR-0025 or at the next boundary. The gate tools were built by subagents and reviewed by Neon, not line by line here. Three more unmerged branches are not named by the user: `anvil-audit-fixes`, `abl-dropx`, `abl-no-lossweight` (and the backup `audit-arms-pre-rebase-20261130`). |
| An arm record for `m13-nosearch`; the formal deferral of soft targets in ADR-0135 | With acceptance. |
| Probe fixes: `grad_probe_report.py`'s groups; `value_pretrain.value_logits` leaving out the stack rows (changes the recipe of record); `avg_ckpts.py` (`alloc_fit`, frozen buffers); `anvil.ante.certify` clustering by seed; the ledger's draw-node mean | From the reviews of 12-07 to 12-10. |
| Read hygiene: the bank has carried six or more reads and the 11-07 seed set eleven | Rotate both before v2's first read. |
| The infrastructure survey's remaining findings; the project map, the standing-rules prune, the design doc's §3d′ and §13 | The documentation pass. |
| The stale-data pass: about 67 GB of probe sums; the critics and gate caches; `d4-critic-fullvis` | Keep the fresh set `onp405-0` to `onp405-7` and the pair-fork set. |
| The single-occurrence crashes, the copier's token mapping (531 in one searched iteration), the copier's mana copy and the other fork candidates | The upstream worklist, unchanged. |
| The engine benchmark and port; the short format, Pauper, a second format; shipping the network | Deferred as before; the last is the user's call on timing. |

## Consequences

- **A milestone that set out to attribute a gain found there was none to attribute where it looked.** The lesson for v2's ladder: a recipe question is asked from a checkpoint that is still improving.
- **One standing rule is born with this close** ([standing-rules.md](../standing-rules.md)): a sizing claim gets a subsample check on data already on disk.
- **A note in place of a rule (the user, 12-10).** The variance between one iteration and the next was high in M13 and probably in earlier arms: `m13-control2/iter-063` and `iter-064` read 2.06 ± 0.64pp apart, and search off's `iter-173` and `iter-177` read 0.5131 ± 0.0039 and 0.4739 ± 0.0040 against the same opponent, `m13-control/iter-064`. A read of one checkpoint may not be the read to prefer for an arm. The draft's rule (verdicts on a last-five average named before launch) is not adopted.
- **Not adopted (the user, 12-10):** a rule against launching a GPU run beside a generation. The mistake is inelegant and did no measured harm.
- **Not adopted (the user, 12-10):** a rule that a cell mean of value minus outcome is split by decisive and capped games before it is read. The three false readings it answers came from the trainer and the critic scoring a capped game differently (0 against about 0.5); the pre-charter outcome contract removes that cause.
- **No number of M13 is compared with a v2 number** except through a bridge read made for the purpose.

## The user's answers (12-10)

1. Is the verdict's wording right, in particular "answered in the negative for the plateau"? **The user, 12-10: the draft reads as reasonable; no change asked.**
2. Decision 2: does the recipe of record stay as written, or is search off named as the base recipe now? **As drafted.**
3. Decision 6: is the order of the three pre-charter pieces right, and is the next milestone numbered M14? **As drafted.**
4. Decision 7: do the package pins lift now? **Yes (the user leans so; this session agrees: nothing is running and no arm is planned on this kernel).**
5. Which of the unmerged branches merge? **All of them, and the work is cleaned up.**
6. Do the four proposed standing rules go in? **The sizing rule goes in. The GPU rule does not. The last-five rule becomes a note. The split rule is dropped.**

## Addendum (2026-12-10, the documentation pass): the infrastructure survey's remaining findings, routed

The housekeeping table sends the [11-09 survey](../ops/infra-survey-2026-11-09.md)'s remaining findings to the documentation pass. The pass routes them below. The routing is the pass's own and no user decision is behind it; the next scoping session can amend it. "Checked" means read against `main` or the box on 12-10; nothing was built or changed.

**Before v2's first long launch.** Each of these decides whether an unattended run is covered, and the box is quiet until then.

| Finding | State, 12-10 |
|---|---|
| 3. The phone path | Not built. `alert()` reads `ANVIL_NOTIFY_CMD` from the environment only, and the user manager's environment does not set it (checked). The ntfy topic is the user's to give. |
| 10. The memory watchdog picks its kill set by command-line substring; a sampler unit that dies mid-run | Not built: `scripts/memory_sampler.sh` still classes a process by `anvil.training.rl` in its command line (checked). [ADR-0134](ADR-0134-m13-build2-one-queue.md)'s addendum found the classes cover the learner's workers, so this is hardening and not a hole. |
| Finding 4's leftovers: the supervisor's pid is checked by number alone; a reboot without `pause` reads `failed` and is not resumed; a supervisor killed alone can read `gone` | Not built: `_alive` takes a pid only, while the command's pid carries its start time (checked). The reboot and the lone-kill cases are not rechecked. |
| 6. Deliberate waits are unbounded and silent | Not built: the supervisor raises no `waiting` alert (checked by grep; the heartbeat's fields are not read here). |
| 8. A pause line records `done` | Not built in the launcher: `anvil/runs.py` does not read the loop's self-written stop mark (checked by grep). The line belongs to the value anchor, which v2's recipe may not carry. |

**With v2's loop definition** (the pre-charter table's "loop config prune" row). Each changes what the loop counts or guards, and v2 rewrites the loop.

| Finding | State, 12-10 |
|---|---|
| 11. The multi-row form of the casts, share, entropy and veto guards | Not built. M13 added `--guard-action rollback`, which absorbs a one-off breach without a human; the baselines are still single-row. |
| 12. Wall accounting counts some waits and not others | Not rechecked. |
| The paired read's progress rows written on a timer | Not rechecked. The read is schedule-head machinery and goes with the prune. |
| A game that never ends but keeps asking | Not rechecked. |
| R3. Double notifications | Not rechecked. |

**The user's call, any time.**

| Finding | State, 12-10 |
|---|---|
| R1. The standing watcher's full retirement | `anvil-watch.timer` still ticks every ten minutes; `scripts/final_read.py` and `scripts/fleet_bench.py` still register with it; the unit copies are in `scripts/systemd/` (checked). |
| R4. Two remote-control units | Both `anvil-rc-server.service` and `anvil-remote-control.service` are loaded (checked). |
| Stale launcher state | 134 state files under `~/.local/state/anvil/runs/` and 132 unacked alerts of 568 in the queue (checked). `prune` is not scheduled. |
| A hook that warns on a launch without `--launched-by` | Not built. |

**Closed since the survey.** The `anvil.runs stop` verb, the generation-phase memory hold and the port check were built in M13's Build 2 ([plan](../design/m13-plan.md), routed table). The launcher refuses a launch beside a live run under 8 GB of available memory (the record, 12-08 15:38). Findings 1, 2, 4, 7, 9, 13 and R2 landed with `infra-boundary-fixes`. The `orphaned` state and its refusals are described in [run-checkin.md](../ops/run-checkin.md). The two stale docstrings ADR-0126 named are not rechecked beyond a grep that finds no "no timer" text in `anvil/runs.py`.

## Addendum (2026-12-10, night): the deeper documentation pass is routed to its own session, and the routing tables above move to a registry

The housekeeping table does not name the deeper documentation pass that the [M13 plan](../design/m13-plan.md)'s routed table carries (the user, 12-05). **It is routed to a side session of the closing session on the user's word of 12-10, and it ran the same night** ([record](../design/m13-running-record.md), 12-10).

That pass seeded one registry, [open-items.yaml](../data/open-items.yaml), from this ADR's three routing tables, the addendum above and the plan's routed table; the view by destination is [open-items.md](../generated/open-items.md). **The tables in this ADR stay as the record of the close and are not updated; a later session changes an item's state or destination in the registry.** Six rows of the plan's table are named by none of this ADR's tables or decisions and are carried in the registry with the plan's own disposition: one training seed an arm (`O-043`), the optimizer-state restore (`O-044`), the allocation detach (`O-045`), surface distillation (`O-046`), Neon's five open questions (`O-047`) and the re-deferred list that begins with a Spellbench entry (`O-050`). Two more, the retrain from a fresh network (`O-048`) and v2's value architecture (`O-049`), are spoken to by decisions 5 and 6 without being routed, and are carried as candidates for v2's scoping.
