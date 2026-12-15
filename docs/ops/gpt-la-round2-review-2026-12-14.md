# Astra's review of the lookahead pilot's second round before launch (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-round2/brief.md`. The build reviewed is `4169fd8`; the fixes are `6575344`, merged to `main` in `e506b93`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| A rejected pilot command run under the round-2 selector removes the pilot's decision files before it refuses | The session read `_cmd_decide`: the three files are unlinked before `decide_lines` reaches its pilot-only refusal | Holds; fixed (the destination is checked before any unlink; a fence on every command's and driver's destinations and run names; round 2's smoke is `l2smoke`) |
| An exact t of 1 or 2 divides to a float under it | The session read `summarize`: t is the float quotient | Holds; fixed (`paired_arms.exact_t`, read by the chain's lines and the close's rule bands) |
| A grid killed alone leaves its trainer writing beside a relaunch | The session read `run()` and the lock: only the grid held it | Holds; fixed (the subprocesses hold the lock; a test kills the parent alone) |
| A pause during a read's startup can miss a run directory | Not checked | Declined: it is in the harness's scheduling loop and `anvil/runs.py`, older than this build |
| A recall with no positives exits 4 | Read | Declined: 7,780 positives stood in the pilot's 109,736 rows |
| Exit 2 becomes 1; the standalone reads driver checks the shakedown before a dropped dose; a side read's failure can hold the deciding read; a late STOP can publish an outcome | The helper reproduced each before fixing | Fixed, each with a test |
| The lift prints beside the pilot's only when confirmed, without its error; the searched share is not printed | Read | Fixed: both branches print both lifts with errors, and the windows searched and the positive rate print beside the recall |
| Keep tau 0.0128 | Neon reaches the same reading apart from Astra | Kept |
| The lines' meanings should be softened | A reading the session agrees with | Written into the plan as limits below the agreed lines (`d190d84`) |

The suite reads 1,010 passed on the fixed build, and the pilot's strict close, `decide --check` and `doses` read as before.

---

**[I] Verdict — launch after three targeted fixes, in order.** Protect the two rounds’ evidence from cross-round writes (roughly 50 lines), fix exact statistical boundaries (20 lines), and make fit recovery safe when the grid process dies alone (10–20 lines), each with regression tests. [R] Then complete the planned §8c teacher preparation and freeze its hash. [I] I would keep **τ = 0.0128**, the agreed decision lines and the experimental design. I found no deterministic obstacle to the ordinary clean launch from main after that preparation.

## 1. Launch-blocking findings

Paths below are relative to `scripts/` unless otherwise indicated.

| Priority | Finding | Smallest fix |
|---|---|---|
| 1 | **[C] The closed pilot can be damaged by a rejected command.** With the round-2 selector inherited, pilot `decide` attempts to unlink the pilot’s existing `lines.json`, `final.json` and `precon.paired.json` before rejecting the round. I reproduced this with intercepted unlinks. `lookahead_reads.py:3293–3304,1911`. The reverse directory mistake also reaches the unlink in `:3245–3256`. | [I] Check the selector and resolved destination against the owning round **before** withdrawing any evidence. Retain withdrawal for legitimate recomputation within the same round. |
| 1 | **[R] Standalone drivers have the same exposure.** An inherited `OUT_DIR` can overwrite the other round’s `doses.json` and remove its lines before incompatible evidence is rejected. `v2_lookahead_round2_reads.sh:41,63–65,99`, `v2_lookahead_shakedown.sh:63,82–84`, `v2_lookahead_reads.sh:57,84–85,138`. Both smoke generations default to `lasmoke`. A foreign `NAME` can reach the global identity replacement and log rotation in `final_read.py:104–109,431–436,473–479`. | [I] Fence both production directory trees and run prefixes in both directions, including explicit Python output paths. Give round 2 a separate smoke name. Check before redirects or mutation. |
| 2 | **[C] Exact t boundaries can decide incorrectly.** At 5,000 pairs, 435 differences of +1 and 406 of −1, remaining differences zero, give exactly t=1. `summarize` returns `0.9999999999999999`. At 10,000, 595 up and 561 down reproduce it. The chain would stop at line 1 or choose line 5 incorrectly. An exact t=2 example also returned `1.9999999999999996`. `lookahead_reads.py:203–208`, `paired_arms.py:49–53`, `arm_close_report.py:195–217`. | [I] Share an exact equality check using doubled score differences. For positive sum S, sum of squares Q and positive variance, return k exactly when `(n−1)S² = k²(nQ−S²)` for k=1,2. Preserve other floats, including the pilot’s recorded statistics. Test score rows. |
| 3 | **[I] A killed grid can leave a live trainer writing into a restarted fit.** Only the grid holds `grid.lock`. Its subprocess can survive SIGKILL of the grid. A quick relaunch can then reset its unfinished directory and start another writer. `lookahead_fit_grid.py:156,382–384,489,605–613`, `v2_lookahead_round2.sh:145–147`. | [I] Pass the lock descriptor to training and evaluation subprocesses with `pass_fds`, or have each writer hold an equivalent lock. Test parent-only death and immediate relaunch. |

## 2. Unattended execution and recovery

[R] The ordinary stage skips are well designed. Generation requires DONE and a recomputed lift, fit requires a readable finished selection and contract, shakedown requires bound completion evidence, and strength re-enters the driver while reusing completed arms. The chain strips the principal path/name overrides (`v2_lookahead_round2.sh:63–64,103,129,168`).

[R] Literal t=1 confirms line 1 and gives line 6 on strength. Literal t=2 gives line 4. Nonfinite t gives no verdict. The defect above occurs upstream of those comparisons.

| Remaining defect | Small fix |
|---|---|
| [I] A pause during read startup can miss newly created run directories, or resume can clear a newly delivered STOP. A searched arm could continue for hours. `v2_lookahead_lib.sh:101–108`, `anvil/runs.py:1174–1181,1236–1241`, `anvil/bridge/harness/orchestrator.py:924–926`. | [I] Check the chain STOP continuously in the harness scheduling loop, including after local STOP cleanup. |
| [R] Fit polling and `wait` normally work. The chain deletes any fit STOP, treats every nonfinished successful exit as paused, and its signal trap only forwards the signal. A late STOP can still publish OUTCOME. `v2_lookahead_round2.sh:69–74,128–149,189–193`. | [I] Clear only chain-owned markers, distinguish `paused`, `finished` and malformed state, remember trapped signals, and check STOP before terminal publication. |
| [R] Driver exit 2 becomes 1 (`round2.sh:77–83`). The standalone strength driver checks shakedown before recognizing a line-2 drop (`round2_reads.sh:63–79`). | [I] Preserve 2 and check the dropped selection first. |
| [R] Zero allocation positives cause exit 4 despite recall having no line (`lookahead_reads.py:2884–2885`, `v2_lookahead_gen.sh:175–177`). Reference pairing failures can prevent publication of a valid primary read, while unavailable pilot G escapes exit 4 (`lookahead_reads.py:2265–2296,3275`). | [I] Allow explicit undefined recall, isolate ancillary failures, and include G in `not_read`. Preserve valid primary lines with exit 4. |

[R] Scientific stops correctly return 0. STOP returns 3, failures generally 1, and unread reports 4. `--resume-on-gone` does not automatically retry an ordinary recorded failure.

## 3. Isolation and fidelity to the plan

[C] The pilot’s strict close and dose handoff still pass. I recomputed its lift at +1.721pp, t=3.217 over 4,998 pairs, and its original strength gain at +1.130 ± 0.376pp over 9,997 pairs. [R] Round 2 also reads pilot generation and fit evidence for the requested lift, recall and G comparisons. Those accesses are read-only.

[R] Unset-selector behavior is not completely unchanged. Generation now checks allocation even for pilot smoke (`v2_lookahead_gen.sh:121–124`), the shared library honors inherited `CHAIN_DIR` (`:42–49`), and standalone `paired --line lift` can apply the selected rule to foreign arms (`lookahead_reads.py:2833–2842`). [I] Bind that diagnostic to registered bases.

| Stage | Review |
|---|---|
| Generation | [C] The 500 matchups are disjoint from pilot generation and evaluation. Deck checks pass in main. The review worktree lacks the installed deck copies. |
| Fit | [R] Correct teacher, teacher-relative limits, T=.05, rate 1e−5, 4,000 steps, 500-step evaluations and earliest eligible checkpoint within one best eligible matchup SE, including zero. [C] The 32 anchor store/seat entries match the pilot. |
| Shakedown | [R] Correct teacher, 500 games each at 20270519, stops at ≥10 caps, ≥3.5% vetoes, any dose crash/skip, or absolute pass gap >2pp. |
| Strength | [R] Correct three networks, bases 20270517/18, 10,000 games each and four comparisons. Only R2−T05 decides. The ordinary close still needs its manually populated evidence checked against `round2-lines --check` (`arm_close_report.py:712–727`). |

[R] The chain prints the pilot lift comparison only when confirmed and omits its SE (`v2_lookahead_round2.sh:114–115`, `lookahead_reads.py:3218–3221`). [I] Print both estimates and errors on either branch.

## 4. Allocation and interpretation

[R] Refitting at the loop’s 0.9 weighted-recall pin follows the existing recipe. The recorded offline T05 recall rises from .847 to .901. [C] Pilot realized recall was .9080. Including the 10% exploration floor, the reported head fractions imply expected search shares of **40.5%, 47.9%, 48.8%** for T05 old τ, T05 refit and pilot respectively.

[I] The refit gives search more opportunities to intervene and admits lower-scoring windows into training. At fixed training draws those windows dilute the previous mix. Neither lift nor distilled gain has a guaranteed direction. Calibration uses familiar pilot games and pilot margins, so its recall may transfer imperfectly. It uses no round-2 outcome. Print realized search share alongside recall. Comparing lifts cannot isolate threshold effects or establish shrinkage.

[R] The copy proof checks state keys, shapes, dtypes, tensor bytes, configuration apart from the threshold record, and readback. Pooling binds both file hashes, equal weights and registered pilot completions (`lookahead_reads.py:2189–2226,2391–2489`). [C] The original checkpoint and allocation tensors check out. [I] This is sound conditional on §8c verifying the actual copy. The placeholder remains intentionally unusable.

## 5. Design judgment

[I] Keep the lines, soften the conclusions. Line 1 cannot establish exhaustion of lookahead or test transfer. Step zero can win the one-SE rule despite learning. Line 5 cannot establish equivalence. Fresh strength bases appropriately protect the primary comparison from pilot dose-selection luck. The pooled first-step estimate retains some of that optimism.

[C] Ten targeted tests passed, as did shell syntax checks. [R] I did not launch games, train, write checkpoints or modify either checkout. [I] After the three blocking fixes and §8c, I would launch.
