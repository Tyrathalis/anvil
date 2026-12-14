# Astra's narrow confirmation of the six fixes to the later stages (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-partb2/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| The handoff agrees with the fit grid's real formats | The session ran `fit_doses` on a toy grid of the final evaluator with the toy's schedule: it accepted both selections | Holds |
| A substituted checkpoint passes the handoff | The grid now publishes the chosen evaluation's and checkpoint's digests and the reader requires them | Fixed; Neon refused the substitution on `toygrid4` |
| Six remaining defects (head to head, strict close, doubling, completion, precon, census) | Sent to the helper whole; [Neon's last review](neon-la-final-review-2026-12-14.md) reads each fixed | Fixed |

---

**Verdict — land after named fixes, in the order below. [I]** The six changes in `29cbe61` substantially improve Part B, and the fit reader agrees with the evaluator’s actual formats. I would still hold the later stages. I reproduced acceptance of insufficient H2H routing evidence, a destructive resume path that bypasses the live-writer check, and a successful strict close using a different report from the one the decision verified. The repairs are localized. I see no need to rework the pilot.

**Evidence notation** — **[R]** read from source or artifacts, **[C]** independently recomputed or reproduced offline, **[I]** inferred consequence or recommendation. Line numbers refer to `29cbe61` unless marked otherwise.

## 1. The six fixes

| # | Fix | Status [I] | Evidence |
|---|---|---|---|
| 1 | Production fit handoff | **Partly fixed** | **[R/C]** `lookahead_reads.py:1253–1356`. Contract, schedule, teacher, searched run paths, selection, grid position, eligibility and checkpoint hashes now agree. Both toy grids refuse correctly. The publication still lacks an independent digest of the chosen evaluation and checkpoint. |
| 2 | One decision path, shakedown binding and invalidation | **Partly fixed** | **[R/C]** `lookahead_reads.py:1360–1408,1480–1536,1913–1930`. The stale verdict and missing completion cases are refused. Both no-survivor cases work. A missing doubling tag can erase a completed doubling from the decision. Failed direct recomputation can leave an old final decision standing. |
| 3 | Queue-bound H2H and frozen recipe | **Partly fixed** | **[R/C]** `h2h_read.py:186–331,496–540`; `v2_lookahead_reads.sh:58–60,146–166`. Fixed counts, queue membership, scheduled games and ordinary recovery are substantial improvements. Changed-identity recovery and routing evidence remain unsafe. |
| 4 | Strict close and applicability | **Partly fixed** | **[R/C]** `arm_close_report.py:285–415,674–690,755–765`. Role checks and withholding publication on known holds work. I reproduced strict success with contradictory evidence, including an H2H report scoring zero games. |
| 5 | Precon extensions and decks | **Partly fixed** | **[R/C]** `lookahead_reads.py:1466–1477,1539–1555,1938–1953`; reads driver `167–198`. Source and output checkpoint tampering are refused. All 184 installed precon decks matched their source copies. The extension record omits external files the server loads. |
| 6 | Incomplete census and pairing provenance | **Fixed for the original decision statistics and pairing, with a residual reporting gap** | **[R/C]** `lookahead_reads.py:595–614`; `paired_arms.py:111–188,191–245`. Missing jar, schedule metadata, invalid GPP and directory-qualified deck substitutions are refused. An incomplete census plus a crash retains the outcome stop and suppresses both rule statistics. One auxiliary rate still survives. |

## 2. Fit-grid compatibility

**The ordinary handoff agrees with `dd141d5`. [R/C]**

I compared the consumer with `scripts/lookahead_fit_grid.py:125–130,205–243,343–374,641–674`, `lookahead_distill.py:508–512,2098–2102,2326–2330,2524–2529,2935–2940` and `lookahead_inputs.py:55–61,228–248`.

| Binding | Finding |
|---|---|
| Paths | **[R/C]** The producer resolves its output, inputs and searched runs to real paths. The consumer’s resolution and `fit-T{t:g}-lr{lr:g}` directory formatting agree. |
| Contract digest | **[R/C]** Both use SHA-256 of the same canonical JSON serialization. Independently recomputed digests matched both manifests. |
| Selection | **[R/C]** Temperature keys, filenames, labels, `expect`, grid mode and chosen fields agree. The selection’s `G` is scalar. The manifest’s chosen `G` is an object. |
| Evaluation | **[R/C]** The position is `{dose, fit_type, lr, step}`. Temperature, rate and placebo status are in `fit`. The consumer reads the correct fields. |
| Fit completion | **[R/C]** `done.json` has `step: null` inside its grid position, the completed step separately, and checkpoint hashes indexed by decimal step strings. The reader correctly distinguishes these. |

### Offline results

**[C]** `toygrid3` was still running. I checked its completed T0.05, LR 1e-5, step-100 evaluation. The independently streamed checkpoint SHA-256 matched both the evaluation and `done.json`:

`d95bdaf343dc9147b3ec8e1a0678faa4a350c319acab41f936eeb744c1f00f6a`

**[C]** I ran `fit_doses()` against both grids, using the frozen teacher digest and each toy contract’s own searched paths to isolate the schedule checks. Both refused for precisely the expected differences.

| Parameter | Toy | Production |
|---|---:|---:|
| Learning rates | 1e-5, 3e-5 | 3e-6, 1e-5, 3e-5 |
| Steps | 100 | 4,000 |
| Save interval | 50 | 500 |
| Warm-up | 10 | 150 |
| Checkpoints | 0, 50, 100 | 0 through 4,000 every 500 |

**[C]** With only the expected schedule changed in memory to the toy schedule, the unchanged reader accepted both finished `toygrid2` selections, each at step 100 and LR 3e-5. Both selection hashes and both independently streamed checkpoint hashes agreed.

**[I]** This is the right refusal. I found no producer/consumer format mismatch that would itself prevent the production handoff.

### Remaining fit weakness

**[R/C]** The evaluator publishes the selection’s digest, but the selection does not publish the evaluation or checkpoint digest. I replaced a synthetic checkpoint, updated the evaluation and `done.json` checkpoint hashes, and preserved the published selection, position and G. `fit_doses()` accepted the replacement. The subsequent shakedown comparison caught it once shakedown evidence already existed.

**[R/C]** The contract validator also accepted a production-shaped contract with an empty anchor-store list and a different ability table. These inputs are configurable in the evaluator, and the plan specifies the anchor population.

**[I]** Publish the chosen digests at selection time and check the registered anchor population and ability table. The present binding closes the original cross-step substitution but leaves a same-position substitution possible before shakedown.

## 3. Remaining defects, in landing order

### 1. High — H2H can destroy an earlier queue’s recovery evidence

**[R]** `h2h_read.py:209–218,264–279`. Identity mismatch and a queue that never existed both return `None`. The caller deletes all earlier segment counts and replaces the identity record. The live-writer check runs only in the other branch.

**[C]** In an offline simulation with server and launch calls disabled:

- An unchanged identity with a simulated live writer correctly refused.
- Changing the port caused **zero live-writer checks**, deletion of both counts files and replacement of the queue identity. I intercepted execution before server startup.

**[R/C]** The member validator also accepted a run manifest changed to carry `forge_args=["-search"]` and `labels=true`. Those fields are absent from its comparison at lines 231–243. The harness consumes them.

**[I]** Refuse an existing different identity under the same name, or isolate the new queue’s files under a distinct identity. Check existing writers before removing anything. Restore the relevant member checks from `final_read.py`, including search flags, labels and GPU-yield configuration.

### 2. High — Line 5 still accepts unproven routing

**[R]** `h2h_read.py:502–506,513–536`; `lookahead_reads.py:1433–1463`.

The producer counts segment files but validates routing on their aggregate. The consumer accepts a segment with zero requests or missing request counters. It never verifies the report’s `identity_sha256` against the saved queue identity.

**[C]** I supplied one empty routing object per seating, no identity or queue file, and otherwise matching synthetic games. `decide()` accepted the report and returned `precon: true` on a pass.

**[C]** I also changed the routing evidence after saving a decision. `decide --check` still accepted it. `h2h_evidence()` computes the report digest, but `final_decision()` discards it at lines 276–279.

**[R/I]** The fleet merger at `anvil/bridge/fleet.py:121–153` can merge only the surviving children’s counts. Even a present segment file need not prove complete fleet coverage. The report also rehashes checkpoint and ability files at publication without comparing them with the original launch identity.

**[I]** Verify the saved identity, queue membership and launch hashes again at publication and consumption. Require routing evidence for every segment that actually served games, with explicit evidence for idle segments. Retain the full report digest in the decision.

### 3. High — Strict close can publish evidence different from the decision’s

**[R]** `lookahead_reads.py:1558–1622`; `arm_close_report.py:364–452`.

Applicability checks the canonical evidence, then the close independently reads the report named in YAML. For H2H the connection between the two consists of checkpoint hashes and seed base. The report digest and recomputed figures are absent.

**[C]** I exercised the actual strict-close path in memory with the pilot’s arm definition, synthetic completion evidence and resolutions for the applicable triggered rules.

| Case | Strict result |
|---|---|
| Canonical H2H, 240 scored games, score 0.5833 | Exit 0 |
| Alternate report with identical identity, **zero scored games, score 0.9900, SE 0, t +9** | **Exit 0** |
| Alternate recall of 0.01, unresolved | Exit 3 |
| Same recall with `stats_unread` naming weighted recall | **Exit 0** |
| Generation run’s queue changed after completion | **Exit 0** |
| Every read omitted with a nonempty reason, `evidence` key removed | **Exit 0** |

**[R/C]** There are two additional applicability failures.

- The presence of `seed_bases` controls whether paired verification occurs. Removing it and `verified` from the lift allowed the legacy pairing path and strict success.
- Applicability trusts the stored lift line independently of the paired lift being closed. I reproduced a stored `unconfirmed` line with recomputed **t = +4.6613**, a resolution of `lift-confirmed`, every later read omitted, and strict exit 0.

**[I]** Require pilot applicability by arm identity. Require the complete registered read set and declared bases. Compare each report’s digest with the canonical evidence, recompute line 1 against the paired population, and permit `stats_unread` only for the two census statistics following a verified independent outcome stop.

### 4. High — Decision recovery can forget a completed doubling

**[R/C]** `lookahead_reads.py:1516–1535,1604–1608`; reads driver `199–221`.

I reproduced a full doubling that changed an unclear result to pass. Removing only `doubled.tag`, while leaving every arm completion intact, reverted the decision to unclear. Applicability then said **“no doubling of it was played.”**

**[R/I]** Conversely, an existing tag bypasses the pre-game recomputation of eligibility on a doubling retry. The final recomputation may catch the problem only after the extra games.

**[R/C]** Direct `decide` also computes before withdrawing the previous files. Removing a required strength completion caused refusal while the old `final.json` remained. The shell wrapper cleans up this particular failure, but the direct command and failures before reaching that wrapper do not.

**[I]** Bind the doubling choice to the original verified lines. Refuse orphaned doubling evidence, revalidate eligibility on resume, and withdraw existing dependent decisions before a publishing recomputation begins.

### 5. Medium — Completion coverage and frozen recipes are incomplete

**[R/C]** `lookahead_reads.py:1172–1245`. A generation `DONE` containing only a valid `manifest.json` digest passed through `decide()`. The new tranche gate uses this same generic digest checker.

**[R/C]** `arm_runs()` checks the stage, role and base, but does not reapply the frozen recipe to the current run manifests. Changing every strength run’s jar hash to the same different hash still produced a decision.

**[I]** Require the generation and tranche-specific completion file sets, and validate current arm manifests against the registered recipes and completion records. The shared pairing validator correctly enforces agreement between sides, which alone cannot establish the intended experiment.

### 6. Medium — Finish the precon and census bindings

**[R/C]** The precon extension check accepted an extension record with no corresponding pool manifest. `m13_precon_table.py:68–103,116–122` also creates or uses an external embedding table and pool manifest. `anvil/bridge/server.py:493–514` loads them when serving.

**[I]** Include the generated pool manifest and embedding metadata and content digests in the extension record.

**[C]** With an incomplete census and one crash, the shakedown correctly published only `capped` and `crashes` in `stats`, but still published `dose.first_ask_pass_rate_all_asks = 0.9285714` and the corresponding teacher rate.

**[I]** Null that auxiliary rate as well. The original incorrect rule evaluation has been repaired.

## 4. Verification limits

**[C]** Confirmed the requested commit and parent, checked the evaluator commit, ran `git diff --check` and syntax-checked all three changed shell drivers. Eight directly invoked regression checks passed using in-memory fixtures, alongside the additional counterexamples above.

The sandbox’s approval request for temporary-directory execution failed. I therefore used read-only access to the toy artifacts and in-memory copies and fixtures for altered evidence. I did not run the full suite, write to a repository or worktree, access the protected live-run locations, start a server, launch a job or play games.

**[I]** The earlier interpretation questions about a sole surviving dose and precons during a suspended pass also remain open. The code still assumes both interpretations.

**Landing recommendation [I]** — repair H2H recovery and routing first, then strict-close equivalence, doubling and decision invalidation, fit-publication and completion coverage, and finally the remaining precon and census details. The existing tests provide a useful foundation. Add the reproduced counterexamples before landing.