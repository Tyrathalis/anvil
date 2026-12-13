# GPT's code review of the drift instrument and the small fixes (2026-12-13)

**Doc status:** historical · an external review (Astra, through Codex with read-only command access; 10:26 to 10:35), filed as received below the rule; the check table above it is the supervising session's.

The user asked 12-13 for each piece of the next steps to be reviewed by Astra and Neon. The brief is `data/runs/gpt-2026-12-13-code/brief.md`. It reviews two uncommitted diffs in helper worktrees on commit `c0700f1`: the drift instrument (`O-084`) and the 12-12 reviews' small fixes (`O-082`). Both verdicts are to land after named fixes; the fixes went back to the helpers at 10:45.

## What this session checked

| Finding | Check | Result |
|---|---|---|
| The drift summary clusters by (store, game), so a read given as two mirrored seat stores is treated as twice as many independent games (both reviewers). | Read `ratio()` in the worktree's `scorer_drift.py`. | **Confirmed.** Sent back: one cluster mode for the summary and the comparison. |
| `first_ask` is censored on the student's games and not on the teacher's, so it biases own minus teacher (Neon); Astra would lead with it, qualified. | The mechanism follows from the rule as written: on a policy's own games the stored pick is its own. Neon's synthetic case is not rerun. | **Neon's reading taken.** `first_game` leads; `first_ask` stays as a within-store diagnostic. |
| The unpaired comparison pools the correction across sides and can print an error of zero (both). | Not rerun. | Sent back. |
| `check_mu` keyed by store overwrites one seat with the other (both). | Not rerun. | Sent back. |
| The close report drops skipped games of head-to-head reads; all three closed ones have a skip (both). | Read the six arms' `skips.json`: 3631 in both seats of `ctl2i063`, 1672 in seat 1 of `ns173`, 1218 in seat 0 of `ns177pin`. | **Confirmed.** Sent back; the live head to head's close needs it. |
| A paused generation can be resolved, ingested and marked done as complete (Astra). | Not rerun; the harness's normal return after a STOP is as the record of 11-29 describes. | Sent back. |
| A pairing whose output cannot be written, or whose t is infinite, is accepted (Astra); `pair_into` returns 1 against its own contract (Neon). | Not rerun. | Sent back. |
| The record's date rule ignores any added key; dated prose in comments (both). | Read the comment. | Sent back. |
| No closed arm's rule outcome changes; all 32 read records reproduce; the tuck change picks the same cards on every enumerated case (Astra, Neon). | Not rerun. | Taken as the reviewers ran it. |

Not sent back, by this session's choice: an exact launch identity in place of the stamp check, the third round's fit reading store markers, end-to-end coverage fixtures by callback, and the older chain scripts.

---

**A — Land after fixes.** The drift accounting is substantially right, and the existing loss survives the change. Fix the clustering for mirrored reads, tighten the definition of a repeated play, and correct the seat accounting in `check_mu` before using this instrument for a decision.

**B — Land after fixes.** The paired closeout figures and unrounded rule tests check out. The report still loses real head-to-head skips, and the scripts have remaining paths to false success and incomplete generation. The server changes are good to land independently.

I reviewed both worktrees against `c0700f1`. **Read** means source or artifact inspection, **ran** means an independent execution or calculation, and **inferred** means a consequence of the code that I did not reproduce end to end.

## Findings, in order of importance

### 1. A — The individual error bars use the wrong cluster for a mirrored read

**`anvil/training/scorer_drift.py:202–219,245–253,262–289`**

**Read and ran.** `ratio()` always clusters on `(si, g)`. That correctly puts both seats of a self-play game together. For a greedy read supplied as two seat stores, however, it treats the two games sharing a seed as independent.

I checked the six trajectory stores for the no-carry teacher and the second- and third-round 96k students. All six have 2,500 indices, with **zero seed disagreements** at corresponding indices. There are 5,000 games per read but 2,500 independent seed clusters for this comparison.

A synthetic example with two seeds, each giving identical results in its two seatings, produced an SE of 0.2887 with the current summary and 0.5000 when grouped by seed.

The paired `difference(..., "index")` calculation does combine the mirrored games correctly. Consequently the reported difference can have the right uncertainty while the two individual summaries have misleading uncertainty.

**Fix.** Give the summary an explicit seed-clustering mode, retain the physical game count separately, and make the comparison and individual summaries use the same clustering convention. Test a two-store mirrored read.

### 2. B — A paused generation can be accepted and ingested as complete

**`scripts/read_arms.py:59–72`, `scripts/v2_scorer_gen.sh:34–39`, `scripts/v2_scorer_diag.sh:32–42`, `scripts/m13_mc.sh:62–69`**

**Read and inferred.** `purpose_run()` requires only a matching manifest and creation time. It does not require a finished run, a particular seed, the requested index range, or even `games.jsonl`.

This matters because `anvil/bridge/harness/orchestrator.py:691–693` returns normally when a STOP has drained the workers. The command can therefore succeed with games outstanding. `anvil/store/trajectories.py:392–431,518–534` can ingest the available worker frames and outcomes without requiring the full requested count.

The generation script can then write `.done` for a partial store. Relaunch skips it. The fit's store-count check cannot detect that a store is short.

**Fix.** Before ingest or writing `.done`, verify the manifest's seed, start index and requested count, and require the complete expected index set across completed and explicitly skipped games. Reuse the short-run check already used by `scripts/h2h_read.py:289–295`. Preserve the unfinished run's identity for resume.

### 3. B — Head-to-head skips are still missing from the closeout

**`scripts/arm_close_report.py:117–129,240–246`**

**Read and ran.** Only `paired_read()` collects skips. `h2h_read()` ignores the report's `arm_dirs`, and the table deliberately leaves its skipped column empty.

These are actual omissions on disk.

| Closed head-to-head read | Skipped seat-games |
|---|---|
| `m13-ctl2-i063-h2h-ctl` | 3631 in both seats |
| `m13-ns-i177-h2h-ctl` | 1218 in seat 0 |
| `m13-ns-i173-h2h-ctl` | 1672 in seat 1 |

For example, the first read's 19,993 scored games and five voids account for 19,998 of its 20,000 scheduled games. The other two are the skips.

**Fix.** Read `skips.json` through each head-to-head report's `arm_dirs`, retain the seat/run identity in the record, and print the count and indices. Add a head-to-head fixture. The same omission could affect the current live read's eventual close.

### 4. A — `first_ask` is a useful approximation, with two material qualifications

**`anvil/training/dataset.py:680–700,712–726`, `anvil/training/scorer_drift.py:32–51,139–175`**

**Read and ran.** The three algorithms implement their stated set-membership rules. The identity and interpretation of those sets need qualification.

- The loader keys candidates on **deduplicated entity row** and normalized ability. The new metadata uses the first wire option's entity ID. Different physical entities can collapse into one candidate. In the helper's 30-game student sample, I found 1,809 candidate occurrences spanning multiple entity IDs, including 18 chosen candidates. For example, game 38, decision 262 combines entities 37 and 38 for `{T}: Add {U}.` and records only 37. I found no wrong chosen representative in that sample.
- The stored action and the student's greedy argmax can differ. In my two-game CPU evaluation they differed on two of 392 real priority windows, at game 38 decision 502 and game 516 decision 843. Both stored returns were null. Forge can veto a proposed action and ask again.

**Inferred.** A play can also disappear and become available again without that priority action being recorded as made. Spending a mana ability through a payment or reaching a later untap can do this. `first_ask` remembers the refusal indefinitely until the same action key is explicitly made.

I would still lead with `first_ask` among these three measures. It avoids throwing away deliberate repeated uses after a recorded play. It measures the first outstanding teacher demand under a specific identity convention. It does not establish that every removed window is another occurrence of the same underlying mistake.

**Fix.** Correct the docstring, carry the actual stored host separately where available, count ambiguous and unmatched identities, and add tests for merged candidates, vetoes and a play becoming available again. Publish the three rates together.

### 5. A — `check_mu` loses a seat and mixes denominators

**`anvil/training/scorer_distill.py:282–326`**

**Ran.** On the first game of `onp405-0`, selecting seat 0 returned 530 records, 263 joined, zero mismatches and 263 retained. Selecting both `path:0,path:1` returned just one dictionary entry, with 530 records, 267 joined, one mismatch and 266 retained. Seat 1 overwrote seat 0 at `out[sd]`.

`records` counts both seats even when the loader selects one. The helper's own sample shows the same effect with 2,338 records and 1,175 joins.

**Read and inferred.** The game-clustered SE over surviving observations is correct. The interpretation of `mismatched` is too narrow. I found eight positive sampled choices with null stored returns in the first five games of `onp405-0`. `anvil/training/rl.py:419–441` identifies these as vetoed attempts. A veto need not imply that the loader lacks the served candidate or its offline probability.

**Fix.** Key the output by store and seat. Report all sampled records, selected-seat records, joins, vetoes, unresolved labels and genuine candidate mismatches separately. Compare the served choice against the offline candidate where its identity can be established. Add a real or representative two-seat `check_mu` test.

### 6. B — Some reporting failures still result in success

**`scripts/read_lib.sh:10–19`, `scripts/m13_promo_read.sh:38–49,98–119`, `scripts/m13_mc.sh:98,121–137`**

**Ran.** `pair_into` remembered both a nonzero command and a successful command with no result line. A later successful comparison did not clear those failures. However, when the comparison succeeded and the output append failed, **both `pair_into` and `pairs_ok` returned zero**.

I also paired a real arm with itself. `paired_arms.py:95–96` printed `t=inf` for a zero difference with zero variance, and the helper accepted it.

**Read and inferred.** The M13 wrappers independently scrape output, discarding the producer's exit status. `m13_mc.sh` can still print blank winrates and succeed, and its `read` pipeline takes the last `tee` status. Its final report group checks only the last command. Neither wrapper invalidates an existing aggregate `DONE` before a failed report rebuild.

The round scripts defer their extra pairings correctly under their present `set -u`. A failure inside `m13_promo_read.sh`, however, exits the parent round immediately at `v2_scorer_r2.sh:46` or `v2_scorer_r3.sh:55`. Later reads do not run in that case.

**Fix.** Check the producer status and report write separately, validate the numerical result, and share one checked implementation across wrappers. Preserve successful stage markers, invalidate stale aggregate success markers, and distinguish report failures from launch failures if later work should continue.

### 7. A — Pairing trusts unrelated indices, and the unpaired variance has a small-sample defect

**`anvil/training/scorer_drift.py:262–289,312–329`, `tests/test_scorer_drift.py:110–128`**

**Read and ran.** The paired residual formula is sound for the verified greedy stores. The CLI has no evidence that arbitrary input files share seeded games. It will pair unrelated stores by index, and it uses the union of keys with zero contributions on missing sides. That estimates a difference over the available populations, which can differ from a comparison restricted to matched games.

For `none`, the implementation pools the finite-sample correction across both arms. The docstring says the variances add. Those calculations differ. One perfect game against one entirely wrong game returned a difference of 1.0 with SE **0.0**, although neither arm has an estimable sampling variance. The new test explicitly endorses the pooled correction.

**Fix.** Carry seed and store provenance in the output, validate the pairing, and report unmatched indices by side. For independent arms, add the two independently corrected variances and return undefined uncertainty when either side cannot estimate it.

### 8. B — The resolver is safer on ordinary relaunch, but timestamps do not prove launch identity

**`scripts/read_arms.py:39–72`, `scripts/v2_scorer_r3.sh:31–43`, `scripts/v2_scorer_fit.sh:15–22`**

**Ran.** The resolver returned the pinned directories for all 18 distinct closed-arm analysis names I checked. It also matched the existing plain, MC and precon markers for `ctl2` and `ns-avg5`, and both existing `i405pin` markers.

**Read and ran.** A finished stage bypasses its launch and `touch`, which is correct. A stamp touched after the report causes `--read` to reject that report. `--purpose` rounds the stamp down to the second. With a simulated stamp 0.9 seconds after the manifest's recorded second, it accepted the existing run.

**Inferred.** Rewriting the shared report or launching concurrently under the same name can defeat the freshness check. A resumed run has an older immutable `created` timestamp. Also, the third-round fit still discovers stores by glob instead of consuming the resolved markers. An interruption after ingest but before writing `.done` can create an extra matching store on relaunch.

**Fix.** Persist the exact launch identity and consume the persisted identities through the fit. Validate marker contents on resume. Use timestamps as a consistency check. Keep the original launch stamp when resuming the same run.

### 9. A — Coverage is a better diagnostic, but the regression test does not establish training coverage

**`anvil/training/scorer_distill.py:210–239`, `tests/test_scorer_net.py:242–283`**

**Read and ran.** Calling `_window` is the right improvement. The fork's `Surfaces.java:753–755` supports the fewer-than-two-options classification. The wider test passed against the actual fork and covers the three named dispatch routes.

Nevertheless, a callback can have a valid mapping and always return `None` from `_window` while the test remains green. A surface can be built in principle and absent from the configured teacher tasks. The test does not exercise either condition.

The broad `except ValueError` also hides other construction failures that normal training would propagate. And `none` includes filtered records, including null returns and mandatory triggers, beyond unknown mappings.

**Fix.** Add representative nontrivial decision fixtures through the actual scorer dataset and assert the expected window and active loss factor. Separate unmapped, filtered and failed construction counts. Narrow the exception handling or report construction errors distinctly.

### 10. A — The fit and eval compatibility claims need narrowing

**`anvil/training/scorer_distill.py:363–369,398–418,454–471`, `anvil/training/dataset.py:655,700,862`, `anvil/training/scorer_loss.py:105–111`**

**Ran.** The helper's plain and drift `eval.json` files have identical SHA-256 hashes. On two real games, I independently evaluated the base and changed implementations with the same examples. Every existing factor matched exactly. The modified plain and drift evaluations also matched exactly. The only added factors were `atk_n_served` and `atk_n_served_free`.

**Read.** There are still observable changes.

- `--eval-only --max-games` now samples a subset. The base evaluator ignored this option. `eval.json` does not identify that subset or its seed.
- `--drift` alone silently enters the training path.
- Candidate-key lists are constructed even with metadata disabled. Other consumers enabling `emit_meta`, including the buffered Q-head trainer, retain the added strings.
- The new attack metric runs during training, including an extra scalar conversion and synchronization. The checkpoint configuration also gains the `drift` argument.

**Fix.** Reject `--drift` without `--eval-only`. Make sampling provenance explicit, or preserve the old eval semantics. Gate candidate-key construction separately, and consider computing the served metric only during evaluation.

I found no change to scorer sampling order, shuffle RNG, training tensors, loss or gradients from the metadata path.

### 11. A — A small numerical edge in the served attack read-out

**`anvil/training/scorer_loss.py:90–94,105–111`**

**Read and ran.** The student formula follows `ScorerNet.combat`. The teacher actually tests `atk_logits > 0` and independently chooses the positive count. Reconstructing that decision from the joint log probabilities can flip a tie. I reproduced it with zero attack logit and seven equal count logits. The helper reported an attack while the teacher's actual comparison holds back.

**Fix.** Decode the teacher directly from its two original heads. Keep the joint distribution for KL. This is a small edge case, and I would not expect it to explain a historical result.

## Preferences and scope

These are lower priority than the defects above.

- **Read.** `scripts/arm_close_report.py:218–220` preserves the date whenever all old fields still agree, regardless of which new fields were added. That works for this backfill. I would make the exception specific to adding `skipped`, and test a later change to its contents.
- **Read.** `scripts/arm_close_report.py:153–177` finds the correct analysis directories today. They are shared by read name across launches. Verify the corresponding report's run identities before attributing an analysis to an old packet. Distinguish a missing anomaly section from a battery reporting no anomalies.
- **Read.** The dated commentary in `scorer_drift.py:1–3` and `arm_close_report.py:218–219`, and the historical introductions in both new B tests, conflict with the present-tense guidance in `docs/style-guide.md`. Describe the contract and leave the history in the registry.
- **Read.** `docs/data/arms/v2-scorer-pilot-r2.yaml:93–98` still attaches the “gain not shown” consequence to `min: 1`. That pre-existing inconsistency remains outside these diffs. The first-round consequence differs. Resolve it separately without silently changing the historical registration.
- **Read.** Keep A's untracked `scratch/` outputs out of the landing commit.

## Short answers to the eight questions

| Question | Answer |
|---|---|
| 1. Drift instrument | **Read, ran.** The three repeat rules are implemented as specified on their chosen keys. Lead with qualified `first_ask`. The ratio SE is correct for independent game clusters. Use seed clusters for mirrored reads. `--pair index` works on the verified stores. Both pass-error directions and the teacher-acts margin bins use the right windows. |
| 2. Fit and eval | **Read, ran.** The observed existing factors are identical on the same games. The training objective and sampling are intact. The implementation adds work and metadata, and changes capped eval selection. |
| 3. Side changes | **Read, ran.** Coverage substantially improves. Its static test catches missing mappings, not missing constructed windows. `check_mu` needs seat-specific accounting. Served attack agreement is correct apart from the tie edge. Removing `_methods_wanted` is safe. |
| 4. Close report | **Ran.** All 32 closed read records reproduced, with 11 gaining only `skipped`. All 18 rule outcomes across five closed arms were unchanged. The first-round budget read is 4,995 pairs, and both disputed second-round reads are 4,997. Head-to-head skips remain missing. |
| 5. Scripts | **Read, ran, inferred.** Ordinary finished-stage relaunch works. Partial generation, stamp reuse, report-write failures, unchecked M13 pipelines and stale success markers remain concerns. |
| 6. Server | **Read, ran.** Correct. I exhaustively compared the old and new tuck completion on 141,736 combinations of valid distinct decoder indices, hand sizes through seven and requested counts through one beyond hand size. Identical selections throughout. The counter now counts asks requiring a fill. Both sampling refusal checks pass. |
| 7. Anything else | **Read, inferred.** Guard the drift CLI, preserve sampling provenance, tighten coverage tests, and clean up historical comments. |
| 8. Verdicts | **A and B both land after the named fixes.** The server portion of B can land independently. |

## What I could not check

- **Ran.** A's two requested test files passed, **20/20**, CPU only. B's three server tests and two non-filesystem closeout tests passed, **5/5**. All changed shell scripts passed `bash -n`.
- **Blocked.** The read-only sandbox prevented pytest from creating temporary fixtures. The approval request for cache-confined test execution failed. Seven B tests requiring temporary directories therefore remain unrun. I independently exercised the closeout, resolver and pairing behavior against existing data and in-memory cases.
- **Ran.** The five closeout dry runs matched the packets produced by intercepting the write path in memory. I streamed the game records. No packet or record was written.
- **Unverified.** I did not run full-population inference, a production fit, live relaunch/resume, a server or any games. I did not measure peak training memory or throughput. The two-game CPU comparison establishes compatibility on that sample, not universal byte identity.
- **Read-only throughout.** CUDA was hidden for torch execution. Neither worktree's Git status changed, and nothing under `data/` was written.