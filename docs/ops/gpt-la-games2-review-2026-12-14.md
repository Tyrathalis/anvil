# Astra's confirming review of the lookahead pilot's games after fixes (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-games2/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Hold the generation for five fixes (recipe by stage, recovery, quarantine against yield voids, file-level reconciliation, bound completion records) | Sent to the helper as Part A; Neon's narrow confirmation checked each | Fixed |
| The later stages' items 6–12 | Routed to the helper as Part B, before the shakedown | Open |

---

**Verdict — launch after named fixes. Hold tonight’s generation.** **[I]** The experiment itself is sound, and the fresh smoke establishes that the ordinary generation and training paths work. I found four remaining launch blockers, in order of importance: enforce the frozen recipe by stage, make recovery safe against stale summaries and live writers, reconcile quarantine with yield voids, and require the training artifacts to exist before accepting an arm. I would also add the missing harness watch to the proposed launch command. The later shakedown, strength and closeout defects can be repaired independently before those stages. I found no reason to redesign the pilot or change its statistical thresholds.

**Evidence notation:** **R** = read from code or artifacts, **C** = independently recomputed or reproduced offline, **I** = inferred consequence or recommendation. Line references are to the uncommitted `la-build` worktree, except where noted.

## 1. Disposition of both previous reviews

### GPT review

| Finding | Status | Evidence |
|---|---|---|
| G1. Resume adopts another experiment’s games | **Partly fixed** | **R/C** `final_read.py:72–131,341–353` binds an atomic identity to a predetermined queue, including content hashes and JVM options. Both smoke identities resolve correctly. Altering a run's GPP, bridge address, format and reask still passed `identity_runs`. |
| G2. Completed queue permanently unreportable | **Partly fixed** | **R/C** `final_read.py:134–148,280–283,359–366` restricts resume to generation-only reads and rebuilds missing or short merged files. A malformed final JSON record raises before repair. A complete-looking stale merge passes. |
| G3. Interrupted attempts lose labels or select wrong frame | **Fixed for the original failure** | **R/C** `selfplay.py:973–1040`, `final_read.py:354–358,398–406` stream the evidence and move an unfinished invocation whole. The harness recomputes remaining indices from surviving workers. There are separate quarantine and recovery defects below. |
| G4. Wrong seats, repeated arms and incomplete pairing | **Partly fixed** | **R/C** `paired_arms.py:93–190` is shared by both readers. Reversed directory order now gives the correct pairing, and missing seats and duplicate runs fail. Wrong arm roles, missing actual seeds and mutually consistent wrong schedules can still pass. |
| G5. Doubling cannot complete a newly earned pass | **Fixed in the normal workflow** | **R/C** `v2_lookahead_reads.sh:105–112,187–202`, `lookahead_reads.py:233–265` enforce unclear, better dose and four bases, and update `final.json`. `v2_lookahead_gen.sh:90–104` gives tranche two alone no verdict. Remaining stale-state issues are below. |
| G6. Shakedown clears absent evidence and stops at equality | **Partly fixed** | **R/C** `lookahead_reads.py:471–555` uses exact fractions, matched populations, denominator checks, skips and yield exclusions. The strict two-point boundary is correct. A census cut short after its first valid ask can still clear. |
| G7. Generation verification insufficient | **Partly fixed** | **R/C** `lookahead_reads.py:578–793` and `v2_lookahead_gen.sh:63–71` add substantial checks. All smoke checks pass. Wrong stage inputs and missing evidence are still accepted in reproduced cases. |
| G8. Populated report breaks project map | **Fixed** | **R/C** `project_map.py:156–178`. I rendered the map with the fresh smoke recall supplied in memory. Named statistics render correctly. `docs_build.py --check` passes. |
| G9. Recall credits unserved asks | **Fixed for the estimator** | **R/C** `lookahead_reads.py:360–413`. An unserved positive now gives zero recall and is reported separately. No positives give an unread result. A materially broken allocation path still needs a gate. |
| G10. Head-to-head uncertainty and provenance | **Partly fixed** | **R/C** `lookahead_reads.py:283–303,919–930` adds matchup uncertainty and checks paths, base and count. I reproduced the historical clustered SE of 0.003694. The underlying resume and closeout provenance remain incomplete. |
| G11. Arm rules insufficiently validate evidence | **Partly fixed** | **R/C** `arm_close_report.py:83–131,245–322,525–548` adds expectations, seed checks, explicit omission and unreadable statistics. Missing required reads still permit exit 0. An omitted paired read crashes the renderer. |

### Neon review

| Finding | Status | Evidence |
|---|---|---|
| N1. Project map report crash | **Fixed** | **R/C** Same populated-render check as G8. The report is also correctly labelled. |
| N2. Resume identity, merge, ingest and watcher | **Partly fixed** | **R/C** Queue binding, restricted resume and argument validation before watcher registration are implemented. The remaining merge and identity gaps in G1–G2 survive. |
| N3. Leak reporting and preflight/verification gaps | **Partly fixed** | **R/C** `lookahead_reads.py:620–727` counts both leak signals and rejects nonzero values. Fork and deck preflight exists for generation. Missing leak evidence passes, and the later drivers lack equivalent deck checks. |
| N4. Pairing coverage and report provenance | **Partly fixed** | **R/C** The shared validator addresses ordinary seat and base mistakes. Reports check selected identity fields. Neither establishes the complete experiment identity or checkpoint roles. |
| N5. Shell supervision and stage sequencing | **Partly fixed** | **R** Shared STOP checks, checkpoint hashes, `$PY`, H2H GPP, tranche watch documentation and doubled-pass precon routing are present. Marker reuse and H2H freshness remain unsafe in some restart sequences. |
| N6. Unserved, NaN, secondary recall and yield filtering | **Partly fixed** | **R/C** Head-only credit, the corrected `(skips + floor)` denominator, merged-outcome filtering and exact shakedown thresholds are present. JSON sanitization works in `lookahead_reads.py`. Training still accepts yield-voided games, and closeout has remaining nonfinite cases. |
| N7. Schema documentation and cross-file references | **Partly fixed** | **R** `docs/data/README.md` documents the new schema, and the arm date is corrected. The fit references still name `scripts/lookahead_fit_grid.sh`, absent from the reviewed tree. The fit-side worktree currently contains `lookahead_fit_grid.py`. |

### Additional recommendations from those reviews

| Recommendation | Status | Evidence |
|---|---|---|
| Neon preference 1. Precon GPP 2 | **Fixed** | **R** `v2_lookahead_reads.sh:47`, arm YAML line 59. All 500 rows are covered at 1,000 games per seat. |
| Neon preference 2. Deterministic tie order and disjoint doses | **Fixed for valid inputs** | **R** `v2_lookahead_reads.sh:63–88`, `lookahead_reads.py:205–208`. Input order breaks ties and overlapping tags are rejected. Completeness of the dose list is separate. |
| Neon preference 3. H2H clustered error | **Fixed** | **C** Historical report reproduced as described under G10. |
| Neon preference 4. Absolute pairs path and empty ability hashes | **Fixed** | **R** `v2_lookahead_gen.sh:65–68`, `lookahead_reads.py:740–743,787–793`. |
| Neon preference 5. Print the unconditional band as `any` | **Fixed** | **R** `arm_close_report.py:412–425`. |
| GPT. Correct anchor independence claim | **Fixed** | **R** `v2_lookahead_shakedown.sh:10–15` now explicitly names the 433 eligible anchor games on 131 schedule matchups. |
| GPT. Seed-index sensitivity | **Fixed** | **R/C** `lookahead_reads.py:125–140` prints it alongside the registered errors. |
| GPT. Document omitted ingest and plain labels | **Fixed** | **R** `quickstart-custom-pool.md:800–802` and generation driver comments. Direct worker loading works on the smoke. |
| Both. Missing regression and integration tests | **Partly fixed** | **R** New tests cover quarantine, binding, manifest changes, report rendering, STOP and doubling. They do not exercise the complete interrupted `final_read.main()` lifecycle or the failure sequences below. |

## 2. New and surviving defects, ranked

### Must fix before generation

#### 1. High — The frozen manifest accepts the wrong experiment

**R** `scripts/lookahead_reads.py:756–793`, `scripts/v2_lookahead_gen.sh:43–71`.

`frozen_problems` checks whether the pairs file belongs to *any* frozen stage. The ability table has the same problem. The teacher hash is enforced only when the checkpoint path string exactly matches the YAML path.

**C** Starting from an otherwise valid generation manifest, each of these independent alterations returned **zero problems**:

| Alteration | Result |
|---|---|
| Substitute the evaluation schedule and its correct hash | Accepted |
| Substitute tranche two's pairs and their correct hash | Accepted |
| Substitute an unrelated checkpoint and hash | Accepted |
| Use the precon ability table and its correct hashes | Accepted |
| Remove search and JVM flags, change serving arguments | Accepted |

I also checked that the installed-deck verifier accepts the evaluation schedule. That check would not prevent the first mistake.

**I — Fix.** Resolve a complete expected recipe from the stage and arm role. For generation, enforce the exact teacher content, generation pairs, merged ability table, search flags, serving policy, census cap, counts and seed. Pin the intended worker/server configuration. Reject unexpected production overrides before starting a server. Preserve deliberately flexible smoke mode.

The same validation should associate the jar's frozen commit with the actual `.commit` and checkout, rather than trusting the sidecar alone.

#### 2. High — Recovery can accept a stale outcome or damage a live invocation

**R** `scripts/final_read.py:97–148,341–406`, `anvil/training/selfplay.py:1018–1040`, `anvil/bridge/harness/orchestrator.py:897–928,1001–1008`.

**C** `merged_complete` accepted an altered winner with every original index present. A simulated truncated final record raised `JSONDecodeError`.

**I** The stale-winner case has a reachable sequence:

1. A worker completes several games, then dies during another.
2. The harness reissues the unfinished game and writes a complete merge.
3. The new quarantine moves the original invocation, including its earlier completed games.
4. Those games replay. The job dies after their worker outcomes land and before the next merge.
5. Relaunch sees complete worker indices and an old, equally complete merged file.

The lift can consume the earlier outcomes while training consumes the replayed frames.

There is also a live-writer hazard. **R/C** `anvil/runs.py:558–578,845–859` treats a terminal `failed` state as dead even when its systemd scope still contains processes. I reproduced that classification with a simulated active scope. Killing only the wrapper can leave `final_read`, its harness or servers alive. A new invocation attempts quarantine before checking server ports.

**I — Fix.**

- Establish exclusive ownership of the queue through the lifetime of its writers. Refuse recovery while an earlier writer survives, including after a wrapper-only death.
- Rebuild the merged outcome file from surviving worker outcomes and the reconciled void ledger on complete recovery. Publish atomically. Treat a torn merge as repairable.
- Validate the actual queue members' GPP, bridge, format, pool, reask, census, observations, and copied `pairs.txt` content before resuming. The harness reads its local copy.
- Publish the harness queue record atomically too. Its current direct write can leave an unreadable record.

#### 3. High — Quarantine and GPU-yield voids disagree with training

**R** `selfplay.py:1018–1040`, `orchestrator.py:52–71,556–569,1001–1008`, `lookahead_data.py:577–600`, `lookahead_join.py:392–396`, `lookahead_reads.py:320–332`.

The yield ledger is keyed only by game index. Quarantine moves worker files but leaves that ledger intact. The loader prefers the worker's own outcome, whereas recall uses the merged status.

**C** I simulated a yield void on a finished smoke game. The training dataset retained the game and recall excluded it. I also applied the harness's void function to a replayed win carrying an earlier voided index. It became `yield_clock`.

**I — Fix.** Reconcile the void ledger with the invocation being removed and the replacement attempt. Preserve an audit trail. Under the supervising session's decision to leave the loader unchanged, prevent the raw training input from silently including yield-voided frames. A conservative generation gate that holds any searched-arm yield void for reconciliation would suffice initially.

The ordinary interrupted-frame failure identified in G3 is addressed. This is a different consequence of moving completed games along with an unfinished one.

#### 4. High — A verified arm can lack the data needed for training or its leak audit

**R** `scripts/lookahead_reads.py:578–727`, `scripts/v2_lookahead_lib.sh:51–93`.

**C** With the smoke's observation index, observations, census and worker logs made unavailable in memory, `verify_arm` still accepted the searched arm. It reported 245 search rows and zero monitored leak windows for seat zero. A plain arm with no visible worker directories also passed `verify_arm` in isolation.

The verifier checks flags and positive search-row totals. It does not establish file-level coverage. The server verifier also accepts fewer model lines than the configured fleet if the remaining lines agree.

**I — Fix.** Before publishing `.done`, require a streamed reconciliation of finished games, complete indexed observation frames, census start/end blocks, search and allocation rows, leak-monitor coverage, and actual workers and servers. Report retained rows and exclusion reasons. Require explicit investigation of missing leak evidence and materially unserved allocation.

Include quarantine in the historical leak audit. Forge writes its tally only on worker shutdown (`AnvilRun.java:1297–1303`), and emits a separate stderr leak diagnostic at lines 2517–2519. A killed worker may never produce its tally.

#### 5. High — Shared completion markers lose provenance and can conceal write failures

**R** `scripts/v2_lookahead_lib.sh:32,51–93`, `scripts/v2_lookahead_gen.sh:84–109`, `scripts/final_read.py:377–381`.

`done_for` validates the checkpoint hash only. It returns before resolving the identity or rechecking the runs, logs and verification report. `mark_done` does not propagate every write failure, and the caller's succeeding `log` can mask its return status. The generation driver's final `DONE` write is also unchecked.

**C** Reusing the smoke's searched seat zero as the plain seat-zero reference produced an accepted 20-pair result of **+5.00pp, t = 1.00**, instead of the correct +10.00pp. Fully exchanging the two arms produced −10.00pp.

**I — Fix.** Bind each completion record to the manifest digest, queue, both run IDs, arm role and verified evidence. Validate that association on reuse. Require successful hash reads and atomic marker publication, propagating failures.

Use queue-specific server segments. Currently the glob includes segments from earlier launches under the same name, and a failed server startup can leave an empty segment that poisons subsequent verification.

I would include this repair in the launch patch alongside fixes 1 and 4.

### Can wait until shakedown, strength reads or closeout

#### 6. High — Explicitly omitting a paired read crashes the close

**R/C** `scripts/arm_close_report.py:428–442,477–480,522–524`.

I reproduced **`KeyError: 'seed_bases'`** by passing the normal omitted representation of `la-lift-pooled` into `base_lines`. The function skips missing records but attempts to format omitted records as computed paired results.

This is a normal pilot outcome whenever a second tranche, doubling or precon read is unnecessary.

**I — Fix.** Skip omitted records in `base_lines`, handle unavailable clustered errors, and test the complete packet with every conditional read omitted appropriately. Also handle a base with zero or one scored pair before `_base_figures` calls `_paired`.

#### 7. High — A close with missing required evidence still succeeds

**R/C** `arm_close_report.py:189–195,245–265,290–302,526–548`.

The current pilot dry-run prints **30 `NOT READ` outcomes and exits 0**. Missing reads never enter `open_rules`. Report expectations check the seed and sometimes a tag, but the recall and shakedown expectations do not require the actual verified run IDs or checkpoint hashes. The H2H expectation does not identify A.

**I — Fix.** Preserve the useful preliminary dry-run, but add a strict close mode requiring every applicable read or an explicit, valid omission. Check report identities against the selected checkpoints and verified arm records. Validate finite statistics before writing read records. `allow_nan=False` alone can raise during serialization, before the intended unreadable-rule exit.

#### 8. High — A dose can disappear from the experiment or change between stages

**R** `v2_lookahead_reads.sh:63–88,124–142,165–202`, `lookahead_reads.py:189–225,233–265,892–916`.

**C** `strength_lines({"T05": 1.3})` accepts a sole dose with no explanation for T025. `final_decision` reports an unsuspended pass and enables precons without H2H evidence.

**I** The agreed interpretation requires an explicit account of both doses. A forgotten tag is currently indistinguishable from deliberate omission in the decision machinery. A separately launched doubling can also combine original completed arms with a newly selected checkpoint under the same tag.

**I — Fix.** Require exactly T05 and T025 across the selection outcomes, with a reason for each exclusion. Bind the initial decision, selected checkpoints, original paired files, H2H and doubling to the same experiment. Validate original bases before spending the doubling games. Invalidate stale downstream decisions on failed recomputation. Bind an existing precon checkpoint to its source checkpoint too.

The one-survivor fail interpretation is correctly marked as awaiting user confirmation. Obtain that confirmation before the strength reads.

#### 9. Medium — Shakedown does not establish complete census evidence

**R/C** `lookahead_reads.py:418–455,498–554`.

The gate requires at least one ask per relevant game and checks explicit cap markers. I simulated truncating two census streams immediately after the first eligible ask. The shakedown returned `go` with no missing-evidence reasons.

**I — Fix.** Require a closed census block for each included game and reconcile its seed/index with the worker and merged outcomes. Preserve the current exact rational comparisons and separate real-choice and all-ask figures. Apply installed-deck verification to the schedule before the shakedown and strength stages.

#### 10. Medium — The H2H pause fix remains vulnerable to stale reports

**R** `v2_lookahead_reads.sh:143–164`, `h2h_read.py:214–232,263–312`.

The stamp is created once and retained over retries. A report newer than that original stamp can survive a subsequent paused attempt. The H2H instrument itself still uses the earlier loose argument-file resume scheme, accepts worker completion without repairing a missing merge, and returns zero on pause.

**I — Fix.** Give each invocation an unambiguous completion result, ideally an explicit pause exit and an atomically published report bound to the actual queue. Check A, B, hashes, schedule, jar, seat routing and completed population. Ensure a failed line-5 recomputation cannot leave an apparently final, unsuspended decision.

#### 11. Medium — Tranche eligibility and pairing provenance remain procedural

**R** `v2_lookahead_gen.sh:90–101`, `paired_arms.py:93–190`.

The pooled-only decision is correctly implemented. The driver does not establish that the original lift earned tranche two, and accepts the original seed from the supplied generation directory. The paired validator checks corresponding manifests against each other, allows missing game seeds, and does not require one common jar across different bases.

**I — Fix.** Before tranche two, validate the initial near-miss decision, exact production base and original arm identities. For every paired stage, validate each arm against its assigned recipe, require actual game seeds and scheduled ordered decks, and reject overlapping roles or invalid skip sets.

#### 12. Low — Documentation and regression details

**R/C** The fit filename mismatch remains. Four existing close packets reproduce byte-for-byte. The two M13 packets differ in their absolute-value rule formatting, with the new magnitude wording and escaped bars. I found no changed decisions in those differences. The generated project map is current.

**I — Fix.** Align the fit-script reference with the landed helper and regenerate the affected historical packets if byte-for-byte reproducibility is expected.

## 3. The proposed generation launch

### Will it play the planned games?

**Yes, under the current defaults and with intact inputs. [R/C]**

| Check | Result |
|---|---|
| Pinned pool | 113 decks |
| Evaluation schedule | 200 rows, 195 unordered matchups |
| Generation | 500 distinct unordered matchups |
| Second tranche | 500 further distinct unordered matchups |
| Overlap between either tranche and evaluation, or between tranches | 0 |
| Generation base | 20270501 |
| Games per matchup per seat | 5 |
| Games per seat per condition | 2,500 |
| Total scheduled games | 5,000 searched + 5,000 plain |
| Default workers, servers, chunk | 24, 2, 27 |
| Installed generation deck differences | 0 |
| Frozen jar, teacher, ability tables and schedule hashes | All matched |
| Forge checkout | Clean at `a56adb3c277f…` |

**C** Both matchup files and their manifest reproduce exactly. Across the nine planned bases, I obtained 21,250 distinct derived stream seeds. None of the nine bases appeared in the 5,863 existing run manifests I scanned.

**R** Forge `AnvilRun.java:1058–1081` derives the seed from base and index and selects the row by integer division by GPP. The generation driver supplies the plan's exact priority-only search flags, greedy no-carry serving and merged ability table. The searched arm has labels, census and observations. The plain arm omits labels and retains census and observations.

**I** These are scheduled counts. The harness can explicitly skip a repeatedly fatal game, and voids or crashes reduce the scored population. Quarantine can increase the number of physical games played through replay.

### Will it refuse anything wrong before playing?

**No. [C]** The wrong-schedule and wrong-checkpoint reproductions in finding 1 rule that out. Production identity needs to be checked by stage and role.

### Will it survive a kill and relaunch?

**Ordinary complete reuse works. Arbitrary interruption recovery is not yet established. [R/C/I]**

The fresh smoke's `search.log` records a successful reuse of the completed queue. Its queue log also records a root STOP before the search stage. The smoke used one-game chunks and quarantined zero invocations, so it did not exercise the production recovery path of moving a partially completed 27-game invocation.

The supervisor's behavior is as follows.

| Event | `anvil.runs` outcome |
|---|---|
| Child exits 0 without a supervisor signal | `done` |
| Child exits 1, 2, 3 or 4 without a requested pause | `failed` |
| Recorded `pause_requested` at child exit | `paused` regardless of child code |
| Supervisor dies and everything in its scope is gone | Eligible for sweep relaunch, up to the configured cap |
| Supervisor dies with command or scope still alive | `orphaned`, no automatic relaunch |

**R** `anvil/runs.py:845–870,1080–1114,1196–1255,1364–1419`. `wait` returns 4 for paused and 1 for failed. `--resume-on-gone` does not automatically retry report failures, rejected verification, or an ordinary child crash.

**C** The proposed command has no `--watch`. Its pause roots consist solely of the generation output directory. The harness listens for STOP in its own run directories. A pause during search could therefore wait for the entire searched arm.

**I** After the code fixes, I would use the following command, adding the driver's documented watch and stall interval while keeping the tranche explicit:

```bash
uv run python -m anvil.runs launch \
  --name la-gen \
  --dir data/runs/lookahead-pilot/gen \
  --launched-by '<session>' \
  --watch 'data/runs/lagen*' \
  --stall-min 120 \
  --resume-on-gone \
  -- env TRANCHE=gen bash scripts/v2_lookahead_gen.sh
```

The root STOP check remains necessary for the interval between arms.

### Does the fresh smoke leave usable training and read data?

**Yes, for this smoke. [C]** I read the four `lasmk2` arm directories through the worktree's validators, independently checked the game seeds and ordered decks, and iterated the actual `SearchedWindows` loader with the teacher's checkpoint configuration.

| Fresh smoke, base 20270591 | Recomputed |
|---|---:|
| Searched / plain games | 20 / 20 |
| Complete searched observation frames | 20 |
| Duplicate or incomplete frames | 0 |
| Search rows | 415 |
| Allocation skips | 362 |
| Head / floor rows | 382 / 33 |
| Unserved rows | 0 |
| Positive head / floor rows | 24 / 0 |
| Weighted recall | 1.000 |
| Search leaks | 0 / 415 |
| Census truncations / scan mismatches | 0 / 0 |
| Identity rows retained by loader | 414 |
| Rows set aside for `old_differs` | 1 |
| Tilted windows | 375 |
| Other windows, thinning disabled | 4,654 |
| Applied non-pass choices with matching indexed and applied option | 22 / 22 |
| Paired lift | +10.00pp |
| By-game SE / t | 6.882pp / 1.453 |
| Matchup-clustered SE | 6.667pp |
| Seed-index-clustered SE | 6.667pp |

**I** This is good evidence that the normal worker-to-loader interface works. The single excluded row is a useful reminder that a clean scan-mismatch check does not establish complete training retention. The smoke is too small to infer lift or allocation quality.

The deliberate omission of ingest is operationally reasonable. Retain the raw worker files, including uncompressed census files, through fit and reconciliation. The current loader accesses these directly.

## 4. What I could not check

- **R/C** All four shell files passed `bash -n`. The tracked diff whitespace check and generated documentation check passed. **23 tests without temporary-directory fixtures passed.** The sandbox prevented creation of pytest fixture directories, and the approval request for an offline run with `/tmp` fixtures failed. I could not complete the fixture-dependent suite.
- **I** Before launch, the most valuable additional tests are interrupted multi-game quarantine followed by a second interruption before remerge, an active-writer relaunch refusal, a yield-voided replay, and substitution of each other frozen schedule and checkpoint.
- **R** I did not launch through `anvil.runs`, start a server, play a game, write repository files or change the worktree. I could not verify live process termination, the sweep timer, actual production throughput, or a four-hour unattended restart.
- **R** I found the fit-side Python helper in another worktree. I did not review its complete implementation or validate a trained checkpoint's handoff to shakedown and precon.

**Bottom line [I].** Preserve the planned games, seed assignments, estimators and frozen decision lines. Repair the generation identity, recovery, quarantine reconciliation and artifact acceptance before spending the overnight run. The later-stage fixes can follow without delaying generation once those protections are in place.