# Astra's review of the lookahead pilot's later stages (Part B) (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-partb/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| `paired_arms.py`'s change is safe for the generation's lift | The lift recomputed on the smoke was unchanged; the generation's lift was read on it | Holds |
| Six fixes before the shakedown | Sent to the helper whole | Fixed or partly; see [the narrow confirmation](gpt-la-partb2-review-2026-12-14.md) |

---

**Verdict — land after named fixes, in the order below. [I]** I would hold Part B before the shakedown. The main remaining risks are accepting a checkpoint other than the fit selected, accepting a head-to-head result from the wrong experiment, and closing on incomplete or incorrectly attributed evidence. There is also a reproducible failure when neither dose reaches strength testing. The statistical rules and ordinary pairing are sound. **The `paired_arms.py` change is safe for the generation’s lift [R/C/I]**, and **no historical decision changed [C]**. I see no need to redesign the pilot.

I reviewed `lookahead-build2` at `09ba5a0`, against its parent `8f03e1f`, which is `main`.

**Evidence notation:** **R** = read from source or artifacts, **C** = independently recomputed or reproduced offline, **I** = inferred consequence or recommendation. Line numbers refer to the reviewed worktree unless indicated otherwise.

## 1. Disposition of the two wait-lists

The status in each row is my assessment of the original finding, including any remaining part of it.

### GPT review, items 6–12

| Item | Status | Evidence |
|---|---|---|
| G6. Omitted paired reads crash the close | **Fixed** | **R/C** `arm_close_report.py:152–161,483–504`. Omitted records are skipped, unavailable errors print `n/a`, and bases with fewer than two scored pairs are handled. I reproduced the omitted and missing-error cases successfully. |
| G7. Missing required evidence permits a successful close | **Partly fixed** | **R/C** `arm_close_report.py:260–306,559–588,623–648`. Strict mode holds missing reads and checks some provenance. I reproduced strict exit 0 with all 30 rules omitted for empty reasons, and with an identity-free recall report. Reversed lift roles also passed the completion-record check. |
| G8. A dose disappears or changes between stages | **Partly fixed** | **R/C** `lookahead_reads.py:200–243,1105–1235`. Both tags and exclusion reasons are required. The fit handoff, shakedown evidence and decisions remain incompletely bound. The no-survivor case fails when binding the lines. |
| G9. Truncated shakedown census clears | **Fixed for the original failure** | **R/C** `lookahead_reads.py:440–491,507–597`. The reader checks starts, ends, expected seeds and matched games. Removing census ends from the historical smoke produced `no-read`. Both later drivers check the schedule’s installed decks. There is a separate reporting inconsistency when an outcome stop coincides with incomplete census evidence. |
| G10. H2H pause, recovery and provenance | **Partly fixed** | **R/C** `h2h_read.py:232–249,307–348`. Explicit pause exit and missing-merge repair are implemented. Resume still uses the old argument record and newest matching runs. I reproduced a false `complete` identity. |
| G11. Tranche eligibility and pairing provenance | **Partly fixed** | **R/C** Part A’s `v2_lookahead_gen.sh:89–100` checks the generation base, completed arms and near-miss result. Part B’s `paired_arms.py:93–236` adds seed, schedule, skip, common-jar and overlap checks. Remaining holes include missing jar hashes and role attribution at close. The tranche check tests `DONE` existence without checking its recorded digests. |
| G12. Documentation and regenerated packets | **Fixed** | **R/C** The fit references now name `lookahead_fit_grid.py`. All six historical packets reproduce exactly against Part B. |

### Neon review, items 4–10

| Item | Status | Evidence |
|---|---|---|
| N4. Omission crash, unavailable clustered error, legacy NaN | **Fixed** | **R/C** `arm_close_report.py:152–161,251–252,483–504,522–544`. Missing clustered statistics are nullable. Invalid numerical values are sanitized before serialization. |
| N5. Frozen recipes and installed decks | **Fixed for the named checks** | **R** `lookahead_reads.py:948–1002,1479–1501`, shakedown driver lines 48–55, reads driver lines 62–72. Production stages resolve their own recipes, and both drivers verify the evaluation decks. H2H and precon still have separate gaps described below. |
| N6. H2H timestamp race, unbound completion, `arms_over`, recovery | **Partly fixed** | **R/C** `v2_lookahead_reads.sh:112–120,163–187`. The timestamp and H2H marker scheme is gone. `arms_over` calls `done_for`. Pause returns 3 in my simulation. Missing-merge repair exists, but H2H lacks queue-bound resume and unfinished-invocation recovery. |
| N7. Different jars, seat types and missing seeds | **Fixed for the reported cases** | **R/C** `paired_arms.py:102–107,162–168,193–204`. Mixed jars are rejected, seat types are normalized and seeds are mandatory. All jars missing remains a loophole. |
| N8. JSON whitespace and quarantine collisions | **Fixed in Part A** | **R** `selfplay.py:973–974,1075–1080`. The patterns accept whitespace and existing quarantine destinations get a suffix. |
| N9. Port excluded from identity | **Fixed in Part A** | **R** `final_read.py:75–93`, `test_lookahead_resume.py:90–96`. Port is explicitly retained and the regression test checks that changing it changes identity. |
| N10. Census precedence, pooling interpreter, documentation, packets | **Fixed for the listed cases** | **R/C** `lookahead_reads.py:579–589` gives incomplete census evidence no census-derived stop. Pooling uses `$PY` and checks the original manifest. The quickstart names the identity file and resume restrictions. Packet differences are as claimed. The incomplete-census statistics issue below survives. |

## 2. Remaining defects, in fix order

### 1. High — The fit handoff can serve a different checkpoint

**R** `lookahead_reads.py:1105–1148`. I compared this directly with the other worktree’s `lookahead_fit_grid.py:299–332,340–363,573–600` and `lookahead_distill.py:2076–2080,2286–2290`.

The ordinary interface agrees. The grid publishes the expected filenames, temperature keys, chosen evaluation path and drop reason. The consumer checks the finished state, both selections, selection file hashes, temperature and the checkpoint hash recorded in the evaluation.

The missing link is between the published selection and the evaluation it points to. The grid’s selection identifies the evaluation by path and includes its step, rate and eligibility. The consumer does not compare those fields with the current evaluation or establish that it belongs to the same contract.

**C** I constructed a finished, two-dose publication in memory. With the selection and its published SHA-256 unchanged, I replaced the chosen evaluation as follows.

| Property | Published choice | Replacement evaluation |
|---|---:|---:|
| Temperature | 0.025 | 0.025 |
| Step | 500 | 3,500 |
| Learning rate | 1e-5 | 3e-5 |
| Contract | Original | Different |
| Inside limits | Yes | No |
| Checkpoint | Original | Different, matching the replacement evaluation’s SHA |

`fit_doses()` accepted it. Its output combined the replacement checkpoint and step with the original selection’s learning rate.

**R/I** The grid also permits configurable rates, step counts, teacher and input runs. A finished exploratory grid with the two expected temperatures can pass this handoff without establishing that it is the pilot’s production grid.

**Fix [I]**

- Have the grid publish the chosen evaluation and checkpoint digests directly in its selection or finished manifest.
- Require agreement on contract digest, grid position, temperature, step, learning rate, dose versus placebo, eligibility and checkpoint digest. Check the fit’s `done.json` checkpoint entry too.
- Validate the production grid contract against the frozen teacher, expected searched inputs and registered schedule.
- Resolve the published evaluation and checkpoint to the intended fit directory. Check dropped publication metadata consistently as well.

This is the first fix because a mistake here contaminates every subsequent read.

### 2. High — The reads driver does not establish the complete decision from its evidence

**R** `v2_lookahead_reads.sh:71–100,122–192,222–246`; `lookahead_reads.py:1151–1235`.

Several good protections have been added. In particular, the selected dose hashes are compared with the shakedown’s dose list, original arms go through `done_for`, and a newly earned pass waits for H2H evidence.

Four problems remain.

**a. The shakedown verdict is independently editable. [R/I]** The driver verifies the dose checkpoint and dose run list in the JSON, then trusts the separate `.verdict` file. It does not compare that verdict with the JSON verdict, verify the teacher’s arms and hash, or check the shakedown `DONE` digests. A stale `go` beside a stopped report can admit that dose.

**b. Neither dose surviving is a broken normal outcome. [R/C]** The reference stage deliberately skips its games when `READ` is empty, at line 138. `bind_lines()` nevertheless unconditionally opens the teacher’s strength completion records at lines 1177–1181.

I reproduced:

```text
no-dose-read
bound: no completion record /offline/405-20270511.done.json
```

The pure `strength_lines()` function works. The complete bound decision fails. This applies when both doses stop, both drop, or one stops and the other drops.

**c. The later checks trust the previously calculated decision. [R/C]** `lines_problems()` verifies the doses file hash and the hashes of the paired files the lines happen to list. It does not recompute the verdict, better dose, exclusions or H2H eligibility. It does not revalidate the original completion records.

Starting with a bound +0.4pp unclear read, I changed the stored verdict to pass and removed a strength completion record. `lines_problems()` returned `[]`. `bind_final()` then accepted H2H metadata carrying the expected checkpoint hashes but no score, error or t, and a nonexistent report. The resulting decision had `precon: true`.

**d. Failed retries can leave an earlier final decision standing. [R/I]** At line 164 the H2H stage removes `h2h.json`, but an exit 3 or instrument failure at lines 179–180 leaves the earlier `final.json` and copied report. Similarly, doubling removes its paired evidence at line 237 without withdrawing the previous final decision before the new games or pairing. Subsequent precon execution does recompute some state, which limits the damage. The published decision itself is still stale.

**Fix [I]** Make a single decision-validation path reconstruct the lines from current, verified evidence. Use it before H2H, doubling, precon and close. Validate the shakedown report and teacher binding, recognize the zero-survivor outcome without reference arms, and withdraw dependent decisions before recomputation. Require the saved H2H summary to match the full report by digest and recomputed statistics.

The test driver at `tests/test_lookahead_reads.py:608–707` stubs most of the checks and game-producing commands. Add regressions that exercise these actual binding functions together.

### 3. High — H2H publishes a stronger identity than its resume logic establishes

**R** `h2h_read.py:207–249,281–348`; `selfplay.py:883–915`; `final_read.py:151–172`.

The new pause exit and atomic report publication are useful. The underlying recovery scheme is still substantially different from `final_read.py --resume`.

- The saved arguments identify checkpoint and schedule paths, without their content hashes. They omit port, fleet configuration and other execution details.
- Resume discovers the newest qualifying directories by purpose, count and seed base. The initial identity does not bind a predetermined queue.
- `merged_complete()` checks index coverage. It does not validate actual seeds, ordered decks or agreement with the current requested schedule.
- The report hashes the checkpoint and schedule files **at reporting time**. The reported GPP comes from the current arguments.
- There is no equivalent live-writer check or unfinished-invocation quarantine.

**C** In an in-memory simulation of the actual completed-arm resume path, with server and launch calls disabled, I supplied runs whose manifests had GPP 1 and a different pairs hash, and whose game seeds were wrong. The requested read had GPP 5. The instrument reused the runs, published `complete: true`, reported GPP 5 and the current schedule hash, and the pilot’s `_cmd_h2h()` accepted it.

**C** A separate simulated short-arm result correctly exited **3**. The original pause-exit bug is fixed.

**R/I** There is another recovery issue: the routing counters are written on orderly server shutdown (`anvil/bridge/server.py:1722–1756`). A hard kill after the games finish may leave no counts for that segment. A completed-arm retry cannot reconstruct them. Earlier segment counts can also satisfy the aggregate routing check without proving coverage of the final segment.

**R/I** The driver accepts `H2H_GAMES` and `GPP` overrides, then checks the report against those same values. H2H bypasses the ordinary production recipe validator. For example, a separately launched H2H stage can request a much shorter read and supply its line-5 decision to the pilot.

**Fix [I]** Bind H2H’s identity before queue creation, including both checkpoint hashes, ability files, schedule, jar, serving arguments, ports and seat assignments. Reuse the queue-member, live-writer and recovery safeguards from `final_read.py`. Validate both merged populations through the scheduled-game checks and require credible routing evidence for each segment. Enforce the frozen 5,000 games per seating and GPP 5 independently of the supplied arguments.

### 4. High — `--strict` can close an improperly evidenced pilot

**R** `arm_close_report.py:118–143,260–306,309–342,557–588,623–648`.

Strict mode is an improvement over the previous preliminary-only behavior. It still relies heavily on the operator copying the right facts into YAML.

| Offline case | Result |
|---|---|
| Empty pilot with missing reads | **C** Exit 3, correctly held |
| Every read given `omitted: ""` | **C** Exit 0, all 30 rules `OMITTED` |
| Recall with expected seed at top level, no identity or run list, other reads omitted | **C** Exit 0 |
| Lift with plain records on A, searched records on B, matching teacher hashes | **C** `verified_problems()` returned `[]` |
| H2H with an expected `complete: false`, zero scored games, zero error and the applicable rule resolved | **C** Exit 0. The live line-5 reader rejected the same numerical evidence |

The specific problems are:

- **R** Omission is accepted by key presence. No nonempty reason or applicability check is required.
- **R** `identity_problems()` asks whether the YAML names every identity field supplied by the report. An ordinary report with no identity supplies zero required fields.
- **R** The paired completion check looks at the verify-file digest, its `ok` field, run sets and checkpoint hashes. It does not establish the verified role, queue, manifest digest, stage recipe, or match the verifier’s own run list to the completion record.
- **R** The generation lift is particularly vulnerable to reversal because both sides serve the same teacher checkpoint. Reversing the sides reverses the sign of the lift.
- **R** Strict mode writes read records and the packet before returning its failure status. A held close can therefore overwrite previously published artifacts.

**Fix [I]** Define required identity fields per read kind and pilot stage. Verify them against the actual selected doses and completion records. Require searched versus plain roles for the lift, dose versus teacher roles for strength, and the corresponding original inputs for precons. Validate omissions against line 1, the fit selections, shakedown outcomes and strength decisions. Compute all holds before publishing any strict-close files.

The arm file can retain human resolutions and the user’s doubling choice. The mechanical dependencies should be checked automatically.

### 5. Medium — Precon can use an unverified reference or stale extension

**R** `v2_lookahead_reads.sh:188–221`; `m13_precon_table.py`’s checkpoint-writing block.

Both extended checkpoints are declared with manifest role `dose`, including `pc405`. Consequently the teacher-content requirement in `expected_recipe()` does not apply to the extended reference.

**I** A standalone precon invocation with a changed `TEACHER` can build a fresh extension from that checkpoint. The source marker records whatever source was supplied. Nothing compares it with `lines["teacher_sha256"]` or the frozen teacher before extending.

**R/I** The reuse marker records the source hash but does not bind the extended file’s digest to it. The driver checks the evaluation schedule’s installed decks at startup, whereas the actual precon stage uses the distinct `anvil-precons/` deck set.

**Fix [I]** Check the two original checkpoint hashes against the decision and frozen teacher before extending them. Save an extension record containing source and output digests, table version and relevant build inputs. Verify the actual installed precon decks against their source copies.

### 6. Medium — Shakedown can publish invalid census statistics alongside a real stop

**R/C** `lookahead_reads.py:553–597`.

I removed the census ends from the historical smoke in memory. The resulting verdict was correctly `no-read`, with empty statistics. I then simulated one dose crash. The verdict correctly became `stopped` on the crash, but the report also published:

```text
first_veto_pct = 0.6211
pass_gap_pp    = -1.0291
```

It simultaneously reported incomplete census evidence and omitted these two tests from `stops`.

**I** The close uses `stats`, so it can evaluate census-derived rules that the actual shakedown deliberately declined to evaluate. Retain the valid outcome counts, suppress the invalid rates, and give the close an explicit treatment for the unreadable census rules when an independent outcome stop already settled the dose.

### 7. Low — The paired validator still accepts some unknown provenance

**R/C** `paired_arms.py:111–125,141–168,190–214`.

The common-jar check accepts `{None}`. I removed `jar_sha256` from all four smoke manifests in memory and `validated_pairs()` accepted the read, returning `jar_sha256: [""]`.

The schedule hash and row-count checks are also conditional on the manifest providing those fields, and scheduled decks are compared by basename. **[R]** Thus a directory-qualified precon deck can be confused with an identically named deck elsewhere. The shared validator alone does not establish the frozen stage recipe.

**Fix [I]** Require nonempty jar and pairs hashes, positive GPP, declared row count and exact ordered deck identifiers for the pilot pairing. Keep any necessary historical compatibility in the legacy reader. 

## 3. Decisions that still need explicit interpretation

- **One surviving dose. [R/I]** The arm file still says the interpretation of line 3 awaits user confirmation before strength testing. The code applies it immediately. A sole surviving dose under +0.3pp produces `fail`. Obtain that confirmation before the strength reads, or leave this case unresolved in the decision output.
- **Suspended pass. [R/C/I]** `final_decision()` sets `precon: true` even when `suspended: true`. This is deliberate and tested at `test_lookahead_reads.py:105–110`. The plan says a clear H2H loss suspends a pass until discussion. I would explicitly settle whether the informational precon games should proceed during that suspension. The current implementation assumes they should.

## 4. Safety of the generation’s lift

**Safe for the planned generation. [R/C/I]**

I checked the new scheduling calculation against the harness and Forge:

- **R** `orchestrator.py:752–768` copies the explicit pairs file and records its SHA-256, row count and GPP.
- **R** Forge’s `AnvilRun.java:1060–1081,1258–1267` derives the seeded game, selects its row by `(index / gamesPerPair) % pairNames.size()`, and records the seed and ordered decks.
- **C** Both frozen generation schedules have the registered hashes, 500 well-formed rows, and the expected row assignment for all 2,500 indices per seat.
- **C** I ran the old and new validators against the completed `lasmk2` historical smoke. Their paired rows were identical.

| Historical smoke statistic | Recomputed |
|---|---:|
| Paired games | 20 |
| Matchups | 10 |
| Lift | +10.00pp |
| By-game SE | 6.8825pp |
| By-game t | +1.45297 |
| Matchup-clustered SE | 6.6667pp |
| Seed-index-clustered SE | 6.6667pp |

**R/I** The scoring and paired-difference calculations are unchanged. The additional checks can reject malformed evidence that previously passed. I found no incompatibility with the intended production generation’s output format.

This conclusion is based on source, frozen inputs and the earlier smoke. I did not inspect the running generation.

## 5. Historical packets, records and decisions

**The helper’s description is accurate. [C]**

I compared the parent and Part B artifacts, regenerated the six packets in memory using the historical evidence, and recomputed the changed paired records.

| Existing packet | Difference from parent | Reproduces Part B |
|---|---|---|
| `m13-control2` | Magnitude wording and escaped bars on two rules | Yes |
| `m13-nosearch` | Same formatting change on two rules | Yes |
| `v2-scorer-pilot` | None | Yes |
| `v2-scorer-pilot-r2` | None | Yes |
| `v2-scorer-pilot-r3` | None | Yes |
| `v2-scorer-pilot-h2h` | None | Yes |

**C** Across the 33 existing read records, exactly 13 changed. Each gained precisely these three fields:

- `seed_bases`
- `paired_se_matchup`
- `t_matchup`

Removing those fields recovered the parent records exactly, including dates. The added values matched recomputation. **No recorded score, original error, rule outcome, resolution, waiver or decision changed.**

## 6. Verification limits and landing recommendation

**C** Both changed shell drivers passed `bash -n`, `git diff --check` passed, and ten directly invoked, read-only boundary and decision tests passed. I additionally exercised the fit, binding, census, strict-close, H2H-resume and historical reproduction cases described above.

I used in-memory fixtures for altered evidence and simulated recovery. I did not run the full test suite, start a server, play games, launch a supervised job, write to a repository, or access either protected live-run location.

**My landing order [I]**

1. Bind the selected evaluation and checkpoint to the production fit contract.
2. Repair shakedown-to-strength evidence binding, the no-survivor case and decision invalidation.
3. Give H2H queue-bound recovery and enforce its frozen recipe.
4. Make the strict close validate applicable evidence and roles before publication.
5. Bind precon extensions and verify the precon deck set.
6. Correct incomplete-census statistics and tighten the remaining pairing checks.

The first four are landing blockers. The remaining fixes are localized and should travel with them. The generation’s lift does not need to wait for these later-stage repairs.