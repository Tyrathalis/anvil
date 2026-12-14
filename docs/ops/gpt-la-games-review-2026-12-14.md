# Astra's review of the lookahead pilot's games, reads and arm file (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-games/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Exit 3 without a requested pause reads failed in `anvil.runs` | Read `anvil/runs.py` 845–870 | Holds |
| The defects named | Sent to the helper whole; the confirming reviews ([Astra](gpt-la-games2-review-2026-12-14.md), [Neon](neon-la-games2-review-2026-12-14.md)) checked each | Fixed or routed to Part B |

---

**Verdict — launch after named fixes.** The generation recipe, matchup draw, seed arithmetic and principal paired estimators check out. The existing smoke is usable by the training loader. I would hold the production launch until the resume identity, completion checks, pairing validation, shakedown safeguards and conditional read sequencing are fixed. There is also a reproducible failure in the documentation build once the first report record is written. These are repairable defects in the experimental machinery. I found no reason to redesign the experiment or reopen its frozen limits.

I mark evidence **R** for code or artifact read, **C** for an independent recomputation or offline reproduction, and **I** for an inferred consequence or recommendation. File references are relative to the reviewed worktree unless otherwise indicated.

## Findings, ranked by importance

### 1. High — Resume can silently adopt another experiment’s games

**R** `scripts/final_read.py:187–201,245–264`, `anvil/training/selfplay.py:873–906`.

The arguments file and the queue it supposedly identifies are separate. The script writes the new arguments **before** creating the new queue. `resumable_runs` then finds the newest directories by purpose and checks game count, start index, seed base and queue membership.

**I** A concrete failure sequence is:

1. Read A finishes under a name.
2. Read B uses that name, count and seeds with a different checkpoint. Its arguments file is written, then it dies before creating its queue.
3. Relaunching B finds matching arguments and adopts A’s queue. If complete, it reports A without starting B’s server. If incomplete, it can finish A’s games with B’s checkpoint.

An intervening launch without `--resume` can also leave the arguments file pointing conceptually at the wrong queue. Replacing checkpoint contents at the same path is another route.

**C** With an in-memory alteration of the smoke manifests, `resumable_runs` accepted different Forge flags, labels and games-per-pair.

**Fix:** Bind an immutable read identity to the exact queue ID and both run IDs. Include checkpoint, jar, pairs and ability-table content hashes, effective serving and worker arguments, seats and relevant environment. Validate that identity before either reuse path. Publish the association atomically.

### 2. High — A completed worker queue can become permanently unreportable

**R** `scripts/final_read.py:193–195,245–246,275–285`, `anvil/bridge/harness/orchestrator.py:691–693,719–724,1001–1008`, `anvil/store/trajectories.py:389–391`.

`batches_short` counts worker outcomes and skips. It does not establish that the merged `games.jsonl` exists and is complete. A stop or death after the last worker finishes but before summarization leaves a queue that `--resume` treats as complete. The subsequent report needs the merged file.

The general-purpose flag has another failure mode. A resumed Ante read repeats one-shot ingest even if its first store already exists.

**I — Fix:** Validate exact index coverage and regenerate missing or incomplete merged summaries from worker outcomes before reporting. Resume ingest and certification by verified completed stage, or restrict the new flag to `--skip-ante` until that works.

### 3. High — Interrupted attempts can lose training labels or select the wrong frame

**R** `scripts/final_read.py:197`, `anvil/training/selfplay.py:909–942`, `anvil/training/lookahead_join.py:226–249,392–405`, `anvil/training/lookahead_data.py:581–600`. Forge `AnvilRun.java:1234–1272`.

Forge completes the census and observation frame before writing the game outcome. The purge removes labels from an invocation without its own completed game. The training reader selects the first complete observation frame, with a fallback to the merged outcome.

**I** A death in that interval can leave the first attempt’s complete frame without labels, followed by the replay’s valid frame and labels. The loader can select the former and attribute the latter’s outcome to it. Recall selects the finished invocation instead. The two populations can consequently diverge.

The purge also reads each labels file into memory in full, contrary to the standing streaming convention.

**Fix:** Select a single completed invocation consistently across outcomes, observations, census and labels. Prefer the invocation with its own valid outcome and complete frame. Quarantine unfinished attempts together and stream the cleanup.

### 4. High — The pairing checks accept wrong seats, repeated arms and incomplete reads

**R** `scripts/lookahead_reads.py:75–119,476–477`, `scripts/arm_close_report.py:105–141`, `scripts/v2_lookahead_reads.sh:85–107,141–148`.

Matching manifest seed keys and game indices is insufficient. Neither reader checks the bridged seat or actual game seed. The live reader compares unordered decks, and the close reader takes its matchup solely from A. The declared base check uses a set, so repeated directories and missing seats can pass.

**C** Both readers accepted these alterations of the smoke:

| Input | Pairs | Difference | By-game SE |
|---|---:|---:|---:|
| Correct seats | 20 | −15.00pp | 10.94pp |
| Plain seats reversed | 20 | −15.00pp | 15.00pp |
| Seat 0 only | 10 | −10.00pp | 10.00pp |
| Both arms supplied twice | 40 | −15.00pp | 7.64pp |

These errors can change line 1’s decision.

**R/I** `arms_over` ignores failed `cat` calls, and `_dirs` discards empty fields. If both sides lack one base, the live script can judge the remaining base alone.

**Fix:** Use one validator for live and close reads. Require exactly one run per expected `(base, seat)` on each side, complete index ranges accounting for skips, actual `game_seed(base,i)`, identical ordered decks, correct schedule and matched serving provenance. Reject duplicate rows and missing markers.

### 5. High — The doubling cannot properly complete a newly earned pass

**R** `scripts/v2_lookahead_reads.sh:109–148`, `scripts/lookahead_reads.py:153–183`.

The doubling accepts any tag in `DOSES`. It does not require an unclear first decision, the better dose, or even the original two completed bases. It writes a separate paired result while the precon stage continues to consult the original `lines.json`.

**I** A dose initially at +0.7pp and subsequently at +1.1pp over four bases earns a pass. The existing precon stage still sees `precon: false`. It is also possible to double the other dose afterward.

**Fix:** Persist the original decision and the user’s chosen doubling, validate all four bases, and generate a final decision that drives the precon stage. Enforce one doubling of the original better dose. Carry forward the matching head-to-head result and its suspension status.

Also remove `--line lift` from the stand-alone second-tranche diagnostic at `scripts/v2_lookahead_gen.sh:106–112`. **R/I:** It currently issues an independent line 1 verdict, potentially recommending another tranche. Only the pooled result should decide.

### 6. High — The shakedown can clear absent evidence and stop at exact equality

**R** `scripts/lookahead_reads.py:304–384,574–585`, `scripts/v2_lookahead_shakedown.sh:40–54,63–73`.

The two arms are summarized independently. There is no check of common seeds, seats, matchups, complete census coverage or a usable teacher denominator. Missing denominators produce NaN, whose comparisons are false. A failed recomputation can leave an older `go` verdict in place.

**C** Empty arms produced `stopped: false`. A dose pass rate of 86% against 84% produced `2.0000000000000018` points and incorrectly stopped the dose. The existing test uses an equality case whose rounding happens to go the other way.

**Fix:** Validate the shakedown population, explicitly reconcile teacher crashes, skips and yield voids, require complete usable census evidence, invalidate stale verdicts before reading, and publish results atomically. Compare rational counts by cross-multiplication for the strict two-point boundary. Preserve the separate real-choice and all-ask figures.

### 7. High — Generation verification does not establish the identity it claims

**R** `scripts/v2_lookahead_gen.sh:53–94`, `scripts/lookahead_reads.py:397–469`, `anvil/bridge/harness/orchestrator.py:751–797`.

The jar hash and exact Forge argument checks are useful. Important gaps remain:

- The initial checkpoint and ability hashes are recorded without comparison to frozen expected hashes.
- Explicit pairs bypass the harness’s installed-deck hash check.
- Verification does not check actual seats, game counts, schedule hashes, greedy serving, every server and segment, or actual worker JVM properties.
- `scan_mis` merely has to exist. A nonzero mismatch, or missing option host/index information, can pass.
- The verification does not report `search_leaks` or census truncations. The leak count is required by `docs/standing-rules.md:66`.

**C** An in-memory server log containing a wrong checkpoint on one server, carry enabled on one server, and sampling enabled passed verification. An empty run list also passed the per-run checks.

**I — Fix:** Compare production inputs against the arm’s frozen manifest, call `verify_installed_decks`, validate every actual worker and server segment, and produce a streamed reconciliation including leaks, truncations, allocation failures and identity exclusions. Require investigation before interpreting nonzero leaks. Apply corresponding identity checks to shakedown and strength stages, whose `.done` markers currently bypass most validation.

### 8. High — A populated report breaks the generated project map

**R** `scripts/arm_close_report.py:159–167,363–375`, `scripts/project_map.py:156–169,177–182`.

A report record gets `stats` and `source`. The project map unconditionally reads `score`, `se` and `n_scored`.

**C** Passing the smoke recall record through the new report reader and the ledger renderer reproduced `KeyError: 'score'`. The current `docs_build.py --check` passes because no pilot report record exists yet.

**Fix:** Give `report` its own ledger rendering, including its actual reference and named statistics. Add an integration test that feeds a populated record into the documentation renderer.

### 9. Medium — Recall credits the allocation head for unserved asks

**R** `scripts/lookahead_reads.py:244–269,273–295`, Forge `AnvilRun.java:1918–1924`.

The numerator includes every positive whose allocation is anything other than `floor`. Forge explicitly calls an unanswered allocation request `unserved` and searches it anyway.

**C** A single positive marked `unserved` produced 100% weighted recall without any head selection.

**Fix:** Credit only `by == "head"`. Report unserved asks separately and reject a materially broken allocation path. Missing positives should produce an explicit unread result. Use the same finished-attempt filter for the secondary skip/acts estimate.

### 10. Medium — Head-to-head uncertainty and provenance are incomplete

**R** `scripts/h2h_read.py:69–105,214–231,289–312`, `scripts/lookahead_reads.py:186–196`, `scripts/arm_close_report.py:170–188`.

The existing instrument correctly averages both seatings of a seeded game and estimates uncertainty over seed indices. It supplies no matchup-clustered error. The caller accepts an existing report by filename even if the current invocation paused. The close reader does not check its base, checkpoint paths or expected dose.

**C** I reproduced the earlier scorer head-to-head’s 0.4925 score, 0.003670 by-index SE and t = −2.044. Its matchup-clustered SE is 0.003694.

**Fix:** Add clustered uncertainty on the same index means, validate the report against the chosen dose and base, and make paused and completed invocations distinguishable without relying on file existence.

### 11. Medium — Arm rules need stronger validation of their inputs

**R** `docs/data/arms/v2-lookahead-pilot.yaml:14–23,29–42,139–336`, `scripts/arm_close_report.py:65–88,159–217,408–430`.

The individual bands are correctly specified. Several conditions remain narrative or unenforced. Missing report statistics yield `NOT READ`, nonfinite statistics can yield `not triggered`, and neither causes the unresolved-rule exit. A stale report with the appropriate statistic names can trigger the wrong rule.

**C** The teacher’s YAML flow mapping parses `serving` as `greedy`, with `no carry` and `--abilities …` as separate null-valued keys. The free-form `seeds` block is not validated.

**I — Fix:** Quote that string and validate the seed manifest. Require report identity, finite required statistics and explicit reasons for omitted conditional reads. Distinguish expected omissions from missing required evidence. Update `docs/data/README.md` for the new schema and bounds. Escape the absolute-value bars in the Markdown rule table.

## Answers to the seven questions

### 1. The games

**R/C — The defaults and the draw are correct.**

I independently rebuilt both oriented matchup files byte-for-byte from the main checkout’s pinned pool, and verified the recorded hashes.

| Check | Recomputed result |
|---|---:|
| Pool decks | 113 |
| Possible unordered non-mirror matchups | 6,328 |
| Schedule rows / unordered matchups / decks | 200 / 195 / 111 |
| Eligible matchups before drawing | 6,133 |
| Generation / second tranche | 500 / 500 |
| Overlap with schedule or between tranches | 0 |
| Installed pool deck differences | 0 |

**R** `scripts/lookahead_pairs.py:55–71`, Forge `AnvilRun.java:1059–1085`. The draw is uniform without replacement over sorted unordered matchups, with separately seeded draws and randomized orientation. Forge uses `(i // games_per_pair) % rows`. The generation therefore covers each drawn row five times per seat. The strength scripts and the earlier searched manifests use the same evaluation schedule.

**C** The jar, checkpoint, schedule, both matchup files and all three ability-table files match their recorded hashes. Forge HEAD is `a56adb3c27…`. Both smoke fleets logged greedy serving and carry off. The worker commands had the intended flags and 256 MiB cap. The searched arms had labels enabled, the plain arms did not. This is appropriate for the lift-only plain arm, although the quickstart should say so.

**C** All 20 searched games decoded through the actual loader. It retained 427 identity rows, yielding 378 tilted windows and 4,941 other windows with thinning disabled. All 27 applied non-pass choices had matching indexed and applied host IDs. One was ambiguous at the exact option level. The worker tallies reported **0 leaks in 427 searched windows**.

**R/C/I** Forge `Census.java:35,161–169,209–221` checks the loop guard before suppressing census output. I counted six census-cap markers in the earlier searched read. Raising this logging cap is justified and does not change the loop guard. Extra I/O and wall-clock effects remain possible. Count cap hits on the new games.

**R/I** The generation omits the explicit ingest named at plan line 120. The loader reads worker data directly, which I verified successfully. I would document that deliberate departure and retain the raw worker artifacts through training.

### 2. Resume and supervision

**R/I** The normal same-identity queue resume mechanism is sound in principle. The harness excludes completed and skipped indices, resumes the group and issues new worker directories. Findings 1–3 prevent me from signing off on the surrounding implementation. Without the flag, the substantive generation arguments and regular ingest/report path remain unchanged. The new exception handler suppresses notification for every `SystemExit(3)`, including any future unrelated one.

**R** `anvil/runs.py:845–870,1080–1114,1196–1255,1364–1419` establishes the following.

| Event | Supervisor result |
|---|---|
| Script exits 0 | `done` |
| Script exits 1, 2, 3 or 4 without a requested pause | `failed` |
| Supervisor has recorded `pause_requested` | `paused`, regardless of child return code |
| Supervisor disappears with nothing alive | `gone`, eligible for configured automatic relaunch |
| Supervisor disappears with command alive | `orphaned`, no automatic relaunch |

`wait` returns 4 for paused and 1 for failed. Script exit 3 alone does not create a supervisor pause. A scientific stop or failed experimental line can legitimately finish with exit 0.

**I** Check the root `STOP` between stages as well as the harness directories. Otherwise a pause between arms may allow the next arm to start. Record tranche overrides in the launched command using `env`, and watch `lat2*` for tranche two. The launcher records the command, not an arbitrary inherited shell environment.

### 3. The reads

**R/C** With valid inputs, the paired point estimates, scoring convention, sample SE and matchup sandwich estimator are correct. The latter uses centered sums by unordered matchup and the finite-cluster correction. Pooling across bases retains the common matchup clusters.

| Independent check | Pairs | Difference | Game SE | Matchup SE |
|---|---:|---:|---:|---:|
| Generation smoke | 20 | −15.00pp | 10.94pp | 7.64pp |
| Earlier searched lift | 4,997 | +2.321pp | 0.549pp | 0.616pp |
| Scorer round 3 against no-carry teacher | 4,999 | −0.690pp | 0.667pp | 0.670pp |

The smoke is a plumbing check, far too small to judge the pilot.

**R/C** The assigned bases are correct: generation 20270501, tranche 02, shakedown 10, paired strength 11 and 12, head-to-head 13, doubling 14 and 15, precons 16. I checked the derived game seeds across their intended ranges, the smoke and the 12-05 read. There were no cross-stream collisions or prior uses of the pilot bases in the run manifests I scanned.

**I** Sharing the teacher arms is valid and efficient. The dose estimates are correlated through that reference. Their difference should be evaluated directly on matched games if needed.

**C** The unchanged no-carry teacher’s census reproduced 38 caps in 5,000 games, first-attempt veto 1.760%, and first-ask pass on real choices 85.978%. These match the basis on which the shakedown was designed.

**C** The historical weighted recall is `7805 / (7805 + 10 × 81) = 0.905978`, with estimated by-game SE 0.00978. The smoke had 34 positive head windows and zero positive floor windows. Its reported 100% recall carries little evidence about missed positives.

**R** The primary calculation reads the fork’s margin and allocation verdict directly. It does not perform the Python label matching implicated in `O-086`. On rows with working allocation, it agrees with `anvil/training/search_join.py:403–416`. Finding 9 covers the exception.

### 4. The lines as rules

**R/C** The arm contains 12 reads and 30 rules. I checked the individual equality boundaries, including both doses’ shakedown rules.

| Statistic | Correct implemented band |
|---|---|
| First lift | t < 1 stop, 1 ≤ t < 2 tranche, t ≥ 2 confirmed |
| Pooled lift | t < 2 stop, t ≥ 2 confirmed |
| Dose and doubled gain | < +0.3pp below fail line, +0.3 to < +1.0pp unclear, ≥ +1.0pp pass |
| Head-to-head | t < −2 suspends, score ≤ 0.5 disclosed |
| Recall | < 80% discussed |
| Shakedown | ≥ 10 caps, ≥ 3.5% veto, ≥ 1 crash or skip, absolute gap > 2pp |

**C** All six existing generated close packets reproduced byte-for-byte using the changed close reader and the main checkout’s artifacts.

**I** The bands themselves are good. The computation of the shakedown gap, conditional dependencies, completeness and provenance still need the fixes above. Line 6’s always-trigger rule establishes reporting only when a precon read is supplied. It cannot detect a missing required precon.

### 5. Choices the plan leaves open

**I — Preferences and interpretations**

| Choice | Assessment |
|---|---|
| Schedule shakedown at one game per row | Agree. It covers all 200 rows and repeats the first 50 per seat. |
| Count a skipped game as a crash | Agree. The harness abandoned it after repeated worker failures. |
| Do not play a stopped dose | Agree. Record the reason explicitly. |
| Selection leaves only step zero | Treat as no learned candidate if that interpretation is agreed. Step zero is formally eligible under the frozen selector. |
| Fail when only one surviving dose reads below +0.3pp | Seek an explicit pre-launch interpretation. The agreed line says **both** doses read below it. Preserve the distinction between a stopped dose and a measured loss. |
| 2,000 precon pairs as 1,000 games per seat per arm | Agree. Five games per matchup uses the first 200 of the 500 scheduled rows, all 200 unordered-unique. |
| Missing margins as negatives | Agree for the registered margin-based estimand. Keep the missing-reason counts. |
| Strict line 5 | Agree. The operative agreed wording at plan line 104 takes precedence over the inconsistent implementation note at line 113. |

**C** The 32 anchor stores contain 24 two-seat stores, eight single-teacher-seat stores and two crashed games. The shakedown script’s comment at lines 10–14 overstates matchup independence. After the anchor holdout, I counted **433 training-eligible anchor games on 131 evaluation matchups**. The generation is disjoint from the schedule as promised. The anchor population is not. Correct the comment rather than changing the frozen fold design.

**I** I would also print a seed-index-clustered sensitivity alongside the registered by-game error, since both seat assignments reuse the same underlying seed. On the historical lift it was 0.558pp versus 0.549pp by game. Keep the registered decision statistic unchanged.

### 6. Tests

**R** The new tests cover draw reproducibility and disjointness, hand-computed paired and cluster errors, weighted recall, first-ask filtering, selected manifest and verification failures, rule boundaries, multi-base printing and missing reads.

**C** The three requested test files yielded **14 passed, one skipped and 22 fixture setup errors**. The read-only sandbox provided no usable temporary directory, and the escalation requests to run temporary-file fixtures failed. These were setup errors, so I cannot claim a passing suite. I independently completed the skipped matchup rebuild against main’s data. All three shell scripts passed `bash -n`, and the current documentation check and tracked diff whitespace check passed.

**I — Cheapest additions, in order**

1. Mock server and queue creation to interrupt resume before queue creation, after the last outcome and between ingests.
2. Reuse the smoke directories in reversed, repeated, missing-seat and missing-base arrangements. Require both readers to reject them.
3. Add empty, incomplete, capped-census, teacher-crash and exact 86% versus 84% shakedowns.
4. Use synthetic paired JSON for unclear → doubled pass → precon, wrong-dose doubling, omitted dose and stale head-to-head.
5. Add one unserved positive, a nonzero `scan_mis`, a mixed server log and a nonzero leak.
6. Render a real-shaped recall and shakedown report through the project map.

### 7. Launch decision and remaining uncertainty

**I** Fix experimental identity and interruption recovery first, then pairing and shakedown validation, then conditional sequencing and the generation audit, followed by report integration and the smaller statistical and documentation corrections. Exercise these paths offline before spending the production games.

**R** The referenced `scripts/lookahead_fit_grid.sh` is absent from this worktree and main. The underlying selector exists in `anvil/training/lookahead_distill.py:1302–1328`. I could verify the loader and selector interface, but could not review the promised round script or its actual handoff to the shakedown.

I did not launch a run, start a server, play games, edit repository files or modify the worktree. Live restart behavior, production-scale throughput, the new lift and the trained doses’ results remain unverified.