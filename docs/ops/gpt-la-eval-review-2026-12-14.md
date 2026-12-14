# Astra's review of the lookahead pilot's evaluator, cache and fit grid (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-eval/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| A stale cache or a CPU fallback silently changes the experiment | Sent to the helper; the session decided on one immutable input manifest checked on resume, GPU only unless asked | Fixed; [Neon's confirmation](neon-la-eval2-review-2026-12-14.md) reads it fixed |
| Resume trusts too little evidence; writes are not atomic | Sent whole; a contract and grid position on every artifact, atomic writes | Fixed, confirmed by Neon and by the session's toy kill-and-resume (mid-fit, mid-evaluation, changed input refused) |

---

**Verdict — land after named fixes. Do not launch the generation grid unattended as it stands.** **[Read, recomputed, inferred]** The frozen numerical limits, their populations, the checkpoint-ranking arithmetic and the fit defaults are sound. I independently reproduced the Phase 0 decisions and found strong evidence that the faster evaluator preserves the original figures under the original conditions. The blockers are cache validity, insufficient validation of resumed fits and selections, and unsafe handling of a caller-supplied cache directory. I demonstrated that the present cache accepts a different numerical environment and produces different G values, and that `select` accepts a mixture of doses. These are fixable without redesigning the evaluator or changing the frozen limits.

I reviewed the uncommitted worktree at `6390569`, which matched `main`. **Read** denotes code, documents or recorded evidence, **Recomputed** denotes my own offline calculations or executions, and **Inferred** denotes conclusions, projections and recommendations.

## Ranked findings

### Defects to fix before launch

**1. High — A stale development cache can silently change the experiment.**  
`anvil/training/lookahead_distill.py:1553–1581, 1690–1706, 2184–2205`; `scripts/lookahead_fit_grid.py:108–135, 220–240`.

**[Read]** The cache key includes the teacher and ability hashes, source paths, three data-module hashes, loader arguments, batch size and precision. It omits the source files' contents, the actual expanded anchor-store list when using `--anchor-root`, the model and underlying featurizer implementations, external embedding and pool inputs, and the numerical environment. The grid checks the cached fold and population against its own previously saved manifest. Neither check establishes that the current source data would produce that population.

**[Recomputed]** The existing GPU cache's `matches()` returned an empty difference list against the current CPU environment. On five real batches, using the sharper step-1,500 checkpoint:

| Measurement | Direct CPU bf16 | CPU student, saved GPU teacher |
|---|---:|---:|
| G, 722 tilted windows | 0.00231214 | 0.00238654 |
| Signed void rise | 0.00399830 | 0.00391127 |
| Anchored priority KL | 0.00155721 | 0.00156075 |

Both had the same population fingerprint. Five teacher argmaxes changed. A cache populated with freshly computed CPU teacher outputs gave exactly the direct CPU result.

**[Inferred]** A resumed launch could therefore train against changed source data, evaluate against old data, or mix numerical environments without being refused. The teacher-as-step-zero shortcut also conceals this particular discrepancy by construction.

**Fix.** Bind the cache and grid to a common, immutable input manifest covering the actual runs, worker files, expanded stores and relevant external model inputs. Include the relevant model, loader and feature code, device/backend and numerical versions. Check that manifest on resume and before using cached outputs. For this GPU pilot, refuse an unintended CPU fallback.

**2. High — Resume trusts insufficient evidence that a fit belongs to this grid.**  
`scripts/lookahead_fit_grid.py:144–171, 220–229, 252–277`; `anvil/training/lookahead_distill.py:2383–2392`.

**[Read]** `fit_done` checks selected settings in `config.json`, the existence of `done.json` and checkpoint filenames. It never reads `done.json` or validates checkpoint provenance. It does not establish that a fit used the recorded runs, anchor stores, ability table, fold or implementation. `eval_ok` omits the full ability hash, fold, precision and expected dose/rate/step metadata. The newly produced evaluations are logged without passing through that validation again.

**[Recomputed]** Calling `fit_done` on a completed toy fit with different run and ability arguments still returned success. The outer manifest protects ordinary changes of settings, but cannot establish the provenance of files already present in a fit directory.

**[Inferred]** A replaced checkpoint can be re-evaluated and admitted under the wrong dose. An abandoned directory without a grid manifest can be adopted. A kill during the non-atomic `config.json` write can leave a permanently failing resume. A truncated `done.json` can be accepted.

**Fix.** Record a common contract digest in every fit configuration, checkpoint provenance, completion record and evaluation. Make configuration and completion writes atomic. Validate the completed step count, expected checkpoints and their hashes, and bind each evaluation to its expected grid position. Refuse unexplained pre-existing outputs.

**3. High — `--drop-cache` can recursively delete unrelated files.**  
`scripts/lookahead_fit_grid.py:200–207, 289–293`; `anvil/training/lookahead_distill.py:1589–1593`.

**[Read]** A caller may supply an arbitrary existing directory as `--cache`. If it lacks a manifest, the builder can populate it, removing matching batch files first. The driver subsequently calls `shutil.rmtree(cache)` when requested.

**[Inferred]** A mistaken cache path can destroy unrelated data. This is an opt-in hazard, and the default grid command does not enable deletion.

**Fix.** Require a dedicated empty or recognizably owned cache directory. Restrict automatic deletion to a cache created and owned by this grid, preferably its default child directory. Protect against overlapping source and output paths.

**4. High — Equal population fingerprints do not guarantee equivalent evaluation inputs.**  
`anvil/training/lookahead_distill.py:1069–1125, 1183–1193, 1722–1746, 1764–1781`; `anvil/policy/surfaces.py:72–80`.

**[Read]** The fingerprint covers ordered window identities and flags, plus tilted candidate masks, S, void masks and raw rolls. It omits non-tilted candidate masks, task and factor masks, much of the observation and candidate identity, and the actual `tilt_q` when `tilt_v` exists. Pairing checks only the ability table's `.safetensors` hash, although its JSON determines the key-to-row mapping. It also ignores evaluation precision.

**[Recomputed]** With the test fixture extended to carry both raw rolls and Q, changing only Q changed G from approximately +0.025 to −0.175. `compare_evals` accepted the pair and reported `same_choices=True`. Changing an anchored legal mask to eliminate an entire checked choice also passed fingerprint comparison. Different precision and ability JSON metadata were accepted.

The normal loader derives Q correctly. I verified that invariant throughout the saved cache. The counterexamples demonstrate weaknesses in the guard, without implying those corruptions occurred in Phase 0.

**Fix.** Hash or validate the actual Q used for scoring. Cover the effective factor populations, masks, candidate identities and input snapshot. Require both ability hashes and compatible evaluation numerics. Reject disagreement in the checked rows' per-matchup denominators. Preserve the separate treatment of student-dependent diagnostic subsets.

**5. Medium-high — Selection accepts incompatible fits and an unverified teacher baseline.**  
`anvil/training/lookahead_distill.py:1800–1858, 1922–1942, 2024–2043`.

**[Recomputed]** I selected successfully from the shared teacher, a T=0.05 toy evaluation and a T=0.025 toy evaluation. I could also add a placebo to a dose's candidate set. A trained evaluation relabelled as step zero satisfied the baseline requirement.

**[Read]** The selector checks duplicate `(step, rate)` pairs and the existence of step zero. It does not establish that candidates comprise one dose, one fit type, the expected schedule or an authentic zero baseline. It trusts the stored `inside_limits` flag.

**Fix.** Give grid selection an explicit expected schedule and dose contract. Validate finite G and SE, rate, step, temperature, fit type and baseline identity. Require the complete expected candidate set for a grid. Keep exploratory subset selection available explicitly if useful.

**6. Medium — Interrupted publication can leave misleading completion state.**  
`scripts/lookahead_fit_grid.py:222–229, 279–290`; `anvil/training/lookahead_distill.py:2041–2043`.

**[Read]** Selection JSON is written directly. A resumed manifest retains an earlier `finished` timestamp while the job runs. Old selections remain visible even when an underlying fit is being replaced.

**[Inferred]** A subsequent successful launch repairs the selection, but a reader can observe a partial selection or stale completed result during recovery.

**Fix.** Atomically replace selection files. Clear or supersede completion state at restart and invalidate dependent selections when replacing inputs. Publish final completion only after all selections validate.

**7. Medium — Empty-population handling has two gaps.**  
`anvil/training/lookahead_distill.py:1053–1065, 1314–1376`; `scripts/lookahead_fit_grid.py:174–180, 249`.

**[Recomputed]** A direct evaluation with one correctly labelled batch and another lacking `stream` returned `inside_limits=True` on identical networks. The unlabelled anchored choices disappeared from both stream checks. Separately, an evaluation with no tilted windows correctly returned false, but `eval_line` raised `TypeError` formatting its missing G.

**[Read]** The production `FromData` wrapper requires the stream key, so the first case primarily affects direct callers and malformed inputs.

**Fix.** Require valid stream membership on every relevant window, and format unavailable figures explicitly. Abort the grid with a clear population error when the shared baseline lacks required evidence.

**8. Lower — Fixed-step comparison misses steps when the only shared rate/step key is the shared teacher.**  
`anvil/training/lookahead_distill.py:1998–2018`.

**[Recomputed]** Comparing the two T=0.05 toy rates with their common teacher and `--step 50` or `--step 100` reported no shared step. The shared `(0, None)` prevents the fallback to step-only matching.

**Fix.** Resolve the requested nonzero steps before deciding whether the single-rate fallback applies, and report genuinely ambiguous multi-rate comparisons explicitly.

### Reporting and operational improvements

**[Read, recomputed]** `scripts/lookahead_fit_grid.py:264` uses `d.with_suffix(".log")`. Every default fit resolves to `fit-T0.log`. The toy directory confirms that all four logs were concatenated. Use `d.with_name(d.name + ".log")`.

**[Read]** `lookahead_distill.py:2082–2123, 2255–2267` writes the detailed diagnostics and clustered errors to evaluation JSON, but the many-checkpoint path does not print the detailed report. The grid logs only G and failures. Print a compact checked-limit and diagnostic summary for the selected checkpoints, including their errors.

**[Inferred]** Add a single-writer lock for the output and cache directories. `anvil.runs` protects its named job, but two differently named launches can still target the same paths.

---

## Answers to the seven questions

### 1. Frozen limits

**[Read, recomputed]** The ordinary production populations implement the freeze correctly. Relevant code is `lookahead_distill.py:941–984, 1147–1222, 1280–1377` and `lookahead_loss.py:264–310`.

| Checked quantity | Population | Phase 0 denominator | Assessment |
|---|---|---:|---|
| Priority KL ≤ 0.010 | Other | 116,840 | Correct |
| Priority KL ≤ 0.010 | Full anchor | 275,221 | Correct |
| Toward and away ≤ 1 pp each | Same two populations separately | Same | Correct |
| Other served factors ≤ 0.025 | Each pooled over applicable real choices | X = 807 | Correct |
| Signed void rise ≤ 0.001 | All tilted choices | 11,474 | Correct |

The 807 X choices split into 158 tilt, 135 other and 514 anchor. The hold-out is included exactly once. Pass movement uses the positive and negative parts separately, with zero contributions retained in each denominator.

**[Recomputed]** I reconstructed all 400 checked rows across the 16 evaluations from their matchup sums. The largest absolute difference in either a mean or SE was `2.22e-16`. Each evaluation had 25 checked rows. The three failures were precisely the step-1,000 void readings of the sharper dose and both placebos.

**[Read]** Empty development data, no tilted windows, absent void masks, unexercised served factors and absent anchored streams fail closed. The partial-stream exception is finding 7. Pooled priority, signed pass, by-stream X, hold-out-only figures and diagnostics do not enter eligibility. `compare` retains their checked status separately. Selection uses eligibility as recorded.

**[Recomputed]** I independently rebuilt the 20-of-195 matchup fold and streamed the 32 stores' outcome records. The membership hashes matched. There were 15,360 anchor games, two crashes, 771 hold-out games and 35 additional matchup-fold games.

The helper's **771/806 = 95.66%** is correct for Phase 0. By windows, it is 383,675/402,645 = 95.29%. One hold-out game was also in a development matchup. Of 709 hold-out matchups, 705 also occurred in anchor training. No development matchup occurred in anchor training.

**[Inferred]** The extra slice measures unseen games largely on familiar matchups. That agrees with the Phase 0 calibration. Its percentage should be recomputed for generation.

### 2. Cache and speed

**[Read]** `lookahead_distill.py:1647–1660, 1687–1706, 2224–2247` checks model state keys, shapes, dtypes and tensor bytes before taking the teacher shortcut. I found no step-number-based shortcut. Each student runs separately on the same original batch. Grouping does not concatenate student batches or change their padding.

**[Recomputed]** I streamed all 2,289 saved cache batches, reproduced the fingerprint and the 585,722-window total, and verified Q against the two raw rolls. All 16 re-evaluation checkpoint hashes matched their actual Phase 0 checkpoints.

The helper's `compare_reeval.py` produced exactly **619,955 equal values**. Its lines 9–25 and 42–68 skip fields recursively, including nested teacher figures, and use numerical equality. It does not establish literal byte equality of every output.

I independently compared the old JSON leaves with type-sensitive comparison and packed binary64 comparison for floats. Of 621,923 leaves, 621,651 matched, including **334,888 matching floating-point values**. The remaining differences were timing, checked-status fields and explanatory text. No substantive old numerical result differed.

**[Inferred]** This is excellent regression evidence for the original setup. It cannot validate newly introduced diagnostics, detect stale inputs or establish equivalence across backends. Finding 1 demonstrates the latter directly.

### 3. `compare`, `select` and dose dropping

**[Read, recomputed]** For valid inputs, selection implements the intended ordering. It finds the best eligible G, subtracts that checkpoint's own clustered SE, admits equality, then chooses the earliest step and lower rate. It rejects missing best SE, duplicate step/rate pairs and missing step zero.

| Phase 0 fit | Selected step | G | One-SE cutoff |
|---|---:|---:|---:|
| T=0.05 | 1,000 | 0.00172946 | 0.00152202 |
| T=0.025 | 1,500 | 0.00257182 | 0.00231835 |
| Placebo T=0.05 | 500 | 0.00035066 | 0.00023509 |
| Placebo T=0.025 | 0 | 0 | −0.00000717 |

Both doses survive Phase 0. I also reproduced the paired dose-minus-placebo differences of `0.001379 ± 0.000203` and `0.002572 ± 0.000253`.

**[Read, inferred]** The grid drops a dose when nothing is eligible or the rule selects step zero, including when zero lies exactly on the band. That is a sensible interpretation of the generation rule. The plan's explicit placebo and lower-bound drop test belongs to Phase 0. The generation fit section does not independently spell out the step-zero disposition. Record that interpretation in the plan before launch.

The input-validation defects in findings 4–5 remain material.

### 4. Driver, resume, manifest and cost

**[Read]** The defaults match the plan. Both temperatures, all three rates, linear 150-step warm-up, constant rate thereafter, 4,000 successful optimizer steps, step zero and every 500 steps, batch 64/64/128, fresh AdamW with zero decay and gradient clipping at 1.0. Model weights alone initialize the fit. The pointer ability projection is required to be zero and frozen. The value, allocation and unserved heads are frozen. The saved configuration removes `alloc_fit` and names the merged table.

**[Recomputed]** I checked all twelve toy checkpoint state dictionaries. All four step-zero states matched the teacher. Each trained state changed 208 entries and none of the 53 declared frozen tensors. The four fits each recorded 100 steps, 25,600 windows, 6,400 tilted draws and zero nonfinite steps. Both independently recomputed toy selections chose step 100 at `3e-5`.

**[Read, recomputed]** The toy grid completed. Its subsequent launch reused the fits and evaluations, but ran the cache check and both selections again. I reproduced that control flow with all writing and subprocess execution mocked out. A changed seed was refused. I did not find a separate saved log of the helper's mismatched launch.

| Interruption | Current recovery |
|---|---|
| Mid-cache build | Rebuilds when no completed manifest exists |
| Mid-fit | Restarts that fit from the teacher |
| Mid-evaluation | Reuses matching completed files and recomputes missing ones |
| Mid-selection | Repeats selection, with the publication weakness in finding 6 |

**[Inferred]** The normal command is compatible with `anvil.runs` process-group handling, log monitoring and relaunch. It does not implement graceful STOP handling. The documented example also omits `--resume-on-gone`, so automatic recovery from a dead supervisor requires opting into that launcher feature. I would enable it only after fixing the resume defects.

**[Read]** The manifest records substantial provenance, including fold membership, game-set hashes, store seats, temperatures, rates, seeds, frozen prefixes and thresholds. It does not fully establish source identity or numerical reproducibility. It also overwrites the top-level Git state on resume. Retain the original state and append launch history. Record effective loader defaults, comparator policy, runtime identity and validated output hashes.

#### Budget

**[Recomputed, inferred]**

| Component | Estimated box time |
|---|---:|
| Six full fits | 2.3–2.5 h |
| Cache construction and shared teacher | ~4 min |
| 48 nonzero evaluations | 0.95–1.15 h |
| **Total** | **Approximately 3.4–3.8 h** |

I would reserve **four hours** for a comparable development population.

The old evaluation mean was 287.36 seconds. The two groups of eight took 455.2 and 498.7 seconds, but contained only **five and six actual student forwards** respectively because step-zero checkpoints used the shortcut. The remaining single student took 87.3 seconds. The toy pairs averaged approximately 82 seconds per checkpoint. The reported 57 seconds is an optimistic mixed-group average. Eight genuinely trained students were not demonstrated together.

| Disk component | Approximate decimal GB |
|---|---:|
| 54 checkpoints at 304.4 MB | 16.44 |
| Measured development cache | 6.87 |
| Evaluations, metrics and logs | 0.1 |
| **Total retained** | **23.4** |

**[Recomputed]** The cache measured 6,872,408,378 bytes, with `du` reporting 6.5 GiB. I could not substantiate 3.3 GB from the saved directory. Allow 25–30 GB including temporary files and variation in generation size.

### 5. Diagnostics

**[Read, recomputed]** The calculations in `lookahead_distill.py:1175–1222, 1235–1272, 1379–1436` and `lookahead_loss.py:277–278` are correct on the ordinary loader inputs.

| Selected checkpoint diagnostic | T=0.05 | T=0.025 |
|---|---:|---:|
| `choose_act` KL | 0.007332 | 0.017007 |
| Signed void rise | 0.000483 | 0.000810 |
| Mean positive part | 0.001502 | 0.002483 |
| Greedy void picks, teacher → student | 491 → 492 | 491 → 500 |
| Both-tops-in-S contribution to G | 0.001556 | 0.002140 |
| Conditional G on that subset | 0.001806 | 0.002493 |

I independently counted 49,772 teacher-top-play anchored choices, 491 teacher greedy void picks, 954 fired windows and 944 floor windows from the cache. The fired/unfired and floor/complement weighted means reproduce total G. The full-denominator both-tops contribution reproduces the sums of its conditional subset.

**[Read]** Identity-only void is kept separate. The 12-05 cache has zero such candidates, so that dataset cannot empirically validate nonzero identity-only cases. The recorded GPU greedy counts differ slightly from the previous review's CPU sensitivity figures, consistent with the observed backend differences.

### 6. Tests

**[Recomputed]** I ran **41 tests successfully** across the three requested files using the main checkout's Python and worktree imports, with filesystem-writing fixtures excluded. `git diff --check` passed.

**[Read]** Existing coverage is good for gradient identity, factor masks, known-window arithmetic, eligibility, fingerprint changes, checkpoint ordering and synthetic direct-versus-cache equality. The driver tests are much thinner. In particular, `tests/test_lookahead_fit_grid.py:32–58` accepts dummy checkpoint bytes and an empty completion object.

**[Inferred]** The cheapest high-value additions, in order, are:

1. Change a source snapshot, ability JSON, backend or model dependency while retaining paths. Require cache refusal.
2. Change Q with raw rolls present and change anchored masks with equal counts. Require pairing refusal.
3. Mix doses, insert a placebo, substitute a false zero and omit a scheduled checkpoint. Require grid-selection refusal.
4. Exercise truncated configuration and completion records, replaced checkpoints, interrupted selection and stale completion markers using mocked child processes.
5. Test foreign cache directories and protect an unrelated sentinel file from cleanup.
6. Add nonzero diagnostic examples for identity-only void picks, teacher-top-play agreement and both-tops-in-S contribution.
7. Time and compare one eight-trained-student pass against direct reads on a representative fixed subset.

### 7. Final disposition and scope

**[Inferred]** Fix findings 1–5 before landing, and 6–7 before unattended launch. Fix the fixed-step comparison and logging alongside them. Preserve the numerical freeze and the current checkpoint-ranking formula. The evidence does not justify changing either dose or repeating Phase 0.

**[Scope]** GPU access was unavailable. The sandbox blocked pytest's temporary files, and the approval request for the full offline suite failed. I therefore used the read-only test subset, in-memory probes, streamed data and existing artifacts. I did not execute the remaining 16 fixture-dependent tests, regenerate the GPU cache, run eight trained checkpoints together, perform live kill-and-resume testing or exercise the future generation data. I made no repository changes, launched no jobs or servers, and played no games.