# GPT's review of the lookahead pilot's data path (2026-12-13)

**Doc status:** historical · an external review (Astra, through Codex with read-only command access), filed as received below the rule; the check table above it is the supervising session's.

A helper built the pilot's join, target, loader and the first two steps of Phase 0 ([v2-lookahead-pilot.md](../design/v2-lookahead-pilot.md), build items 2 to 4) in a worktree, uncommitted. The brief is `data/runs/gpt-2026-12-13-la-data/brief.md`; the review ran 15:27 to 15:36 while two other helpers used the box. [Neon's review](neon-la-data-review-2026-12-13.md) answers the same brief. The code reviewed is the first version; the fixes below were made after it.

## What this session checked

This session read the review's findings and sent each to the helper as a fix. It recomputed none of the review's counts. The reviewer's reproduction of the join counts, the dose gains and the placebo on all 5,000 games is a second computation beside the helper's; Neon's is a third.

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | Dropping forced asks loses the target and X supervision of the option the search played: 6,192 forced asks, 1,621 with a target, 154 with an X. | Read the plan: every factor other than the choice is anchored, and a forced ask is the only record of the played option's conditional answers. Neon counted a target on 144 of 490 forced asks of a sample. | **Agreed.** Fix 1: forced asks and successful retries stay as examples with the choice loss off (`choice_on`). |
| 2 | On identity rows a candidate's value is the mean over the options grouped into it, but serving plays the first. | Read `featurize.py:325-349`: the candidate's first wire option is the one executed. Neon found the same and counted 187 candidates grouping different ability keys on a sample. | **Agreed.** Fix 2: the first served option's value alone. The session's own earlier instruction to the helper asked for the mean and was wrong. |
| 3 | The identity join ignores `scan_mis`, `nat_o`, `nat_e` and `nat_k` and takes the first (host, key) hit; two Grist options in game 0 share host, key and label. | Not recomputed. | **Agreed.** Fix 3: the whole contract validated, ambiguity kept as ambiguity. |
| 4 | A game with no matchup in its outcome row is treated as training and can be marked development later: 21 examples in a constructed case, none in the corpus. | Not recomputed. | **Agreed.** Fix 5. |
| 5 | A reissued seed or a damaged census can attach a row to the wrong decision without setting it aside; shown on a fixture with records removed. | Not recomputed. | **Agreed.** Fix 6: one attempt per run and seed, uniqueness checks, the verified prefix of a capped census. |
| 6 | Each loader worker drops its own partial batch: 134 of 79,878 tilted training windows a pass. | Not recomputed. | **Agreed.** Fix 7. |
| 7 | Phase 0's reconciliation cannot give the firing breakdown (6,161 applied, 1,663 passes, 31 sampled natural, 31 void) or the reasons a candidate is outside S. | Read the script's tables. | **Agreed.** Fix 9, with a `tilt_void` key for the evaluator. |
| 8 | The scalar tilt turns a non-finite value into zero where the batched one anchors. | Read the two paths. Neon found the same. | **Agreed.** Fix 4. |
| — | Offline and served choice logits are identical on 1,101 eligible windows of both seats. | Not recomputed. | Taken as the reviewer's result. |

---

**Verdict — land after named fixes.** **Recomputed:** The historical join, the dose gains and the placebo results hold up. I streamed all 5,000 games, reproduced the join counts, and found identical offline training and serving choice logits on 1,101 eligible windows from both seats. **Read and inferred:** The main defects are lost conditional supervision on forced plays, an unjustified averaging rule for the forthcoming identity format, and several ways incomplete or repeated input can silently enter the wrong population. I would keep the existing architecture, fix those issues and the loader’s epoch accounting, then proceed to the disposable fits. I see no reason to discard the historical Phase 0 measurements.

## Ranked findings

I use **Read** for source or artifact inspection, **Recomputed** for calculations I ran, and **Inferred** for consequences and recommendations. Line numbers refer to the reviewed worktree unless qualified.

### Defects to fix

#### 1. High — Forced plays lose their conditional target and X supervision

**Read:** `anvil/training/lookahead_data.py:246–279,312–330`; `anvil/training/dataset.py:725–762`; `anvil/training/scorer_loss.py:149–159`; Forge `PlayerControllerAnvil.java:457–486`.

The loader removes the entire forced decision. The natural decision retains its own conditional labels, which can concern a different spell or a pass. The forced decision has the actual option, target mask, history, and realized conditional answers.

**Recomputed:** Across the crash-free games I found:

| Forced asks | Count |
|---|---:|
| Total | 6,192 |
| With a non-null return | 6,161 |
| With a recorded target, including sub-abilities | 1,621 |
| With a recorded X | 154 |

These categories overlap. In the 54-game sample, 18 forced asks had a nontrivial target mask, 16 had actual target selections and three had X labels. All 16 targeted plays differed from the natural option.

The fixture already contains a regression case. Game 0, `sw=11`, decision 243 naturally chooses Contamination. Forced decision 245 plays a different spell targeting player 1.

**Inferred:** This conflicts with the plan’s requirement to anchor every other factor, and with the GPT review’s explicit treatment of forced calls. Retain applicable conditional examples with a separate choice-loss eligibility mask. Preserve the forced ask’s actual conditioning and target mask. Apply the same principle to successful veto retries, while excluding their reduced-option choice losses. The sample had 24 successful retries, including five with targets.

#### 2. High — The identity target averages options the served network cannot choose between

**Read:** `lookahead_target.py:25–28,132–135,167–173`; `anvil/bridge/featurize.py:325–349`; `anvil/bridge/server.py:1005–1012`; plan line 38.

The identity branch admits a candidate if *any* underlying option has two values and averages all valid options per roll. Serving chooses the **first** underlying wire option. The agreed target specifies one searched option per candidate.

**Recomputed:** The hand-built identity test at `tests/test_lookahead_target.py:245–260` illustrates the problem. The first option has Q = 0.55, the second Q = 0.25, and the implementation assigns Q = 0.40. The executor chooses the first. If the first were void and the second valid, the code would still tilt this candidate.

**Inferred:** Use the searched value of the candidate’s actual first served option, requiring its own two valid rolls, or conservatively exclude many-to-one mappings pending an equivalence proof. Averaging requires a separately agreed execution model. This issue affects the forthcoming generation, not the measured historical label branch.

#### 3. High — The identity join overlooks information the pending fork actually writes

**Read:** `lookahead_join.py:346–375,574–592,613–638`; pending `forge-optid` worktree, `AnvilRun.java:1658–1680,2581–2590`, `SearchDirective.java:43–56,126–147,905–929`.

I also inspected the in-progress fork change. Its identity includes host, ability key, rendered label and ordinal. `oi` indexes the original scan. The writer additionally reports `scan_mis`, `nat_o`, `nat_e`, `nat_k` and natural ambiguity. The Python join ignores those fields and identifies an applied choice by the first `(e, ak)` hit.

**Recomputed:** In historical game 0, `sw=8`, two Grist options have identical host 100, ability key and display string at indices 1 and 2. On a synthetic identity row selecting the second, the join reported attempted index 2 and applied index 1. I also confirmed that a nonzero `scan_mis` was accepted and two row options could map to the same `oi`.

**Inferred:** Validate the complete identity contract, reject or separately reconcile scan mismatches, require unique row and decision indices, use `nat_o` when available, and preserve ambiguity where the realized option cannot be distinguished. Check the actual forced frame against the identity. Add a fixture emitted by the new writer before trusting generation data.

The identity branch also still requires display labels for the independent old matcher. Removing them raises `KeyError`. The pending writer retains them, so that is compatible today, but the claim that identity rows work independently of labels needs qualification.

#### 4. Medium — Missing matchup metadata can leak development examples into training

**Read:** `lookahead_data.py:105–154,374–388,421–432`; `lookahead_join.py:88–94`.

`eligible()` uses outcome decks. A missing matchup is treated as training. Later, `game_examples()` can recover the matchup from the frame header and mark the already-admitted example as development.

**Recomputed:** Removing only the outcome’s `decks` field in memory for fixture game 0, with its matchup held out, produced **21 training examples carrying `x_fold_dev=True`**.

**Inferred:** Resolve one canonical matchup before eligibility and reuse it throughout. Reject unknown or disagreeing keys for split datasets, including anchor stores. Assert the split again at collation or training entry.

**Recomputed:** I found zero such leakage in the supplied corpus. This is a reproducible input-integrity defect.

#### 5. Medium — Reissued games and damaged census records can defeat the join

**Read:** `lookahead_join.py:114–172,220–256,286–294,449–451,481–515,549–593`; existing ingest `anvil/store/trajectories.py:409–428`.

A repeated seed replaces its frame and census block within a directory, while its label rows accumulate. Different directories can each emit the same game. There is no run-wide uniqueness check, and the join does not validate the complete sequence of `alloc` and `search` rows against the census.

**Recomputed:**

- Duplicating one search row in fixture game 0 yielded 29 reported kept rows but only 28 distinct decisions.
- In fixture game 12, removing two intermediate bridge records and marking the shortened census capped allowed `sw=30` to attach to decision 725 instead of 730. Both matchers agreed on the wrong decision.

The second experiment deliberately corrupted a census. Forge’s normal byte cap stops at a prefix and does not itself cause this failure.

**Inferred:** Select one coherent attempt per run and seed before sharding. Validate frame seed, allocation sequence, skip classifications, unique `(seat, sw)` and unique kept decision. Reject unexplained holes, duplicates and retry disagreements. For capped games, retain the verified prefix and count the unresolved suffix. Check the linked natural and forced answers as additional evidence.

#### 6. Medium — A loader pass drops tilted windows separately in every worker

**Read:** `lookahead_data.py:336–341,390–404,525–560`; `scorer_distill.py:100–120`.

PyTorch’s iterable loader applies `drop_last=True` separately to each worker.

**Recomputed:** Using the saved eligible windows, actual development split and four default tilted-worker shards:

| Worker | Training windows | Dropped per pass |
|---|---:|---:|
| 0 | 19,967 | 63 |
| 1 | 19,526 | 6 |
| 2 | 20,426 | 10 |
| 3 | 19,959 | 55 |
| **Total** | **79,878** | **134** |

That gives 1,246 complete tilted batches per pass. With a small enough shard every item in that shard can be lost indefinitely. A completely undersized stream can terminate the generator with an unhelpful exception.

**Inferred:** Combine partial worker batches centrally and carry leftovers across passes. Preserve the exact 64/64/128 batch. Count actual draws, unique windows, leftovers and restarts. Raise an explicit error for an empty stream.

#### 7. Medium — Phase 0’s reconciliation is incomplete

**Read:** `lookahead_data.py:282–309,466–497`; `scripts/lookahead_phase0.py:101–126,139–188`.

The report compares attempted and realized choices for applied non-pass actions, but does not fully reconcile skipped allocation events, sampled-natural outcomes, forced passes, failed applications, attempted membership in S or void candidates. `tilt_tried` is populated on the example and discarded during collation.

**Recomputed:** The raw 7,886 firings break down into 6,161 applied acts, 1,663 passes, 31 sampled-natural decisions and 31 `act_void` decisions. The aggregate report cannot recover this breakdown directly.

**Inferred:** Include these categories and carry attempted choice and per-candidate exclusion reasons through evaluation. In particular, S’s complement combines void, mana, duplicate-label and other exclusions. The later void-mass guard cannot be calculated from `tilt_s` alone.

#### 8. Low — The scalar tilt and batched tilt disagree on invalid values

**Read:** `lookahead_target.py:181–208`; `lookahead_data.py:505–511`.

`tilt_batch` excludes nonfinite Q. The scalar wrapper and `attach_tilt` replace them before calling it.

**Recomputed:** With equal teacher probabilities, both candidates marked in S, Q = `[0.5, NaN]` and T = 0.05, the scalar function returns approximately `[0.999955, 0.000045]`. The batched implementation correctly anchors at `[0.5, 0.5]`.

**Inferred:** Preserve nonfinite Q until the effective mask is constructed, validate positive temperature, and assert the loader’s finite-value invariant. Valid historical rows are unaffected.

### Preferences and hardening

- **Read and inferred — `lookahead_data.py:180–189,563–573`.** Require the checkpoint’s `surface_tasks` explicitly in the production trainer. The default empty string silently omits all six surface tasks. Phase 0 supplies the configuration correctly.
- **Read and inferred — `lookahead_data.py:261–267,447–452`.** Narrow the blanket `ValueError` catch and expose worker-local omission counters. A programming or featurization error currently looks like a rejected stored choice.
- **Read and inferred — `lookahead_join.py:378–382`, `search_join.py:72–89`.** Use exact equality with Forge’s rendered 60-character label for the new allocation-side validation. The shared prefix matcher is more permissive. I found zero actual prefix discrepancies among kept historical options.
- **Read and inferred — `scripts/lookahead_phase0.py:228–230`, `lookahead_data.py:117–118,387`.** Make placebo identity independent of absolute filesystem paths. The current game hash changes when the same run moves or is named relatively.

## Answers to the eight questions

### 1. Is the allocation join right?

**Read:** Forge `AnvilRun.java:1830–1912,2459–2540` increments a game-wide `sw` before allocation, includes skips and floor draws, and writes the acting registered seat. At search rate 1, the census ordinal is the appropriate identity. At lower rates the code correctly declines the allocation join. `Census.java:209–219` confirms the 16 MiB prefix behavior.

**Recomputed:** I walked both entire runs, checking allocation ordinals, seat, phase, turn, option count, allocation source and the subsequent mainline bridge ask against the decisions.

| Reconciliation | Rows |
|---|---:|
| Raw searched rows | 110,214 |
| In three crashed games | −24 |
| Available for the pilot join | 110,190 |
| Census cutoff | −77 |
| Decision fields disagree | −1 |
| Old matcher selects another decision | −827 |
| **Kept** | **109,285** |

Thus 905 are set aside **after** crash exclusion. Total excluded from the raw population is 929.

**Recomputed:** I found 111,546 visible skip events, 12,380 visible floor events, five capped censuses, 2,318 veto retries and 6,192 forced asks in crash-free games. No kept row attached to a retry, the wrong seat, or a different following bridge ask in my independent ordinal walk. The retained rows included 1,277 from 18 games with an explicit game cap.

The remaining field disagreement is seat 0, `inv-0027`, game 741, `sw=20`. The allocation scanned seven options and the natural ask had six. Exclusion is correct.

**Inferred:** The join is sound on these files. The damaged-input and reissue cases in finding 5 prevent a universal guarantee. A game-length cap and a census byte cap must continue to be treated separately.

### 2. Does the target implement the plan?

**Read and recomputed:** For valid historical rows, yes, apart from the plan’s wording ambiguity around multiple options collapsing into one candidate. `lookahead_target.py:103–175` uses raw `v`, requires both rolls finite, includes pass normally, accounts for unsearched options in label collision checks, and ignores lifted values.

For effective S, the arithmetic is

\[
y_i =
\begin{cases}
p_i, & i\notin S,\\
m_S\exp(\log p_i+Q_i/T-\operatorname{LSE}_{j\in S}(\log p_j+Q_j/T)), & i\in S,
\end{cases}
\qquad m_S=\sum_{i\in S}p_i.
\]

**Recomputed:** Equal values, fewer than two effective members, true zero mass, padding and extreme-logit tests passed. The centered float64 implementation is appropriate. A finite log-probability of −1000 can regain mass under an extremely strong tilt, which is mathematically appropriate. Explicitly masked `−inf` never does.

**Read and inferred:** For old rows, taking the first repeated option’s values is a defensible convention. Forge `SearchDirective.java:163–176` forces the first matching label, and the pending decision also matches the natural label in order. The repeats are not separately controllable acts. However, they are not numerically interchangeable. In the two-worker sample, 103 of 204 admitted repeated candidate groups had differing logged value pairs. Document the first-occurrence rule explicitly.

For identity rows, the first served option is the defensible default. See finding 2.

### 3. Is p the served no-carry distribution?

**Read:** `dataset.py:651–711,830–855,969–996,1090–1112`; `bridge/featurize.py:296–349,482–492`; `bridge/server.py:479–526,737–756`; `policy/model.py:573–648,809–837,905–940`.

Both paths use pass at zero, the same entity-row and normalized-ability grouping, option order, ability lookup and information-set history. The target union governs conditional target decoding. Unfit pruning is off by default. Candidate selection precedes the teacher-forced conditional decoder, so the stored choice label does not contaminate the priority logits.

**Recomputed:** On 1,101 tilted windows from both arms’ `inv-0000`, I loaded the actual checkpoint and merged ability table, reconstructed wire history, and compared:

- `PriorityWindows._window` against the serving `Featurizer.example`.
- Candidate rows, SA, kind, ability indices, history, entity inputs and target masks.
- `AnvilNet.forward` against `AnvilNet.act` with zero pass offset, no carry and CPU bf16 autocast.

**Zero choice-logit disagreements** in that comparison.

**Inferred:** The parity is conditional on the agreed serving configuration. Nonzero pass calibration, unfit pruning, schedule binding, carry, changed precision or changed ability tables require corresponding offline changes. The tilt relies on callers to pass correctly masked log-probabilities. In particular, internal `−1e9` sentinel logits should be converted to `−inf` on closed candidates before normalization. The Phase 0 script handles padding correctly.

The final `attach_tilt` conversion to float32 also matters for the future exact-zero-gradient invariant. That invariant needs its own optimizer-level test.

### 4. Is the loader correct?

**Recomputed:** The matchup and anchor inventory is:

| Population | Train | Development | Excluded crashes |
|---|---:|---:|---:|
| Searched games | 4,417 | 580 | 3 |
| Anchor self-play | 11,490 | 28 | 2 |
| Anchor heuristic, teacher seat 0 | 1,916 | 4 | 0 |
| Anchor heuristic, teacher seat 1 | 1,916 | 4 | 0 |
| Tilted windows | 79,878 | 11,474 | Already excluded |

I streamed all anchor game and index records, checked their game and seed correspondence, and sampled the first frame of each of the 32 stores. All eight heuristic stores had the expected teacher seat. Twenty of the 195 unordered pairs were held out. I found zero cross-fold matchup overlap.

**Recomputed:** In 54 searched games, the unthinned streams contained 1,101 tilted windows and 14,658 other windows, with zero overlap, zero forced or retry choice examples and zero window-building errors. The configured 7% draw retained 1,061 other windows, or 7.24%.

**Read and inferred:** The thinning is Bernoulli sampling before expensive window construction. It is reasonable for the fixed batch ratio. It should be disabled when constructing a fixed, exhaustive development population. The three streams cycle independently. With clean unique inputs and fixed worker topology, sharding is disjoint and the seeded shuffle is reproducible. Changing worker count changes ordering and the other-stream sample. The worker-local tail loss is real, as quantified in finding 6.

**Inferred:** Excluding forced and retry choices is correct. Losing their applicable conditional factors is not. The ordinary training split also needs to fail closed on absent identities.

### 5. Are Phase 0’s tables correct?

**Read:** `lookahead_target.py:214–279`; `scripts/lookahead_phase0.py:204–288`.

For each window the gain in points is

\[
50\left[(y(v_0)-p)^\top v_1+(y(v_1)-p)^\top v_0\right].
\]

Movement uses the actual two-roll-mean target. KL is \(D_{\mathrm{KL}}(y\|p)\), TV is half the L1 distance, and pass movement is \(100(y_0-p_0)\). Toward and away are unconditional averages of the positive and negative parts. Each window has equal weight.

**Recomputed from the saved per-window arrays:** All three configurations reproduce their reported aggregate gains. The pilot’s mean S mass is **0.8591336**. The historical reviewer configuration has 91,273 windows, and the allocation join with the older label rule has 90,644.

| T | Reviewer gain | Pilot gain ± game SE | Matchup SE | Pilot KL | Pilot TV | Placebo gain |
|---:|---:|---:|---:|---:|---:|---:|
| .010 | +1.823 | +1.985 ± .026 | .040 | .6603 | .2989 | −.981 |
| .025 | +1.359 | +1.482 ± .022 | .031 | .2679 | .1843 | −.504 |
| .050 | +.922 | +1.007 ± .017 | .023 | .1023 | .1106 | −.207 |
| .100 | +.551 | +.602 ± .011 | .015 | .0324 | .0608 | −.070 |

**Independently recomputed from raw games and the teacher:** On the 1,101-window sample, using a separate probability-space implementation at T = .025:

| Measure | My CPU bf16 recomputation | Helper’s corresponding saved windows |
|---|---:|---:|
| Cross-roll gain | +1.52294 | +1.52086 |
| Placebo gain | −.58519 | −.58579 |
| KL | .29650 | .29611 |
| TV | .20528 | .20507 |
| Mass on S | .88472 | .88476 |

**Inferred:** The small differences are compatible with different inference batching and numerical backends. I did not establish their exact source.

**Recomputed:** At pilot T = .025, movement is .5847 on fired windows and .0506 on floor windows. Unfired windows account for 73.3% of total movement. Pass moves +4.794 points toward pass and −4.462 away, net +.333.

**One acceptance discrepancy:** The reviewer configuration’s full-axis top-change rates are 30.32%, 19.80%, 12.58% and 7.25%. The script’s additional statistic, which excludes changes starting outside S, gives 29.04%, 18.95%, 12.02% and 6.93%. That second statistic is closer to the plan’s rounded figures but measures a different thing. The full-axis result agrees closely with the GPT review’s 30.35% at .01. Keep the definitions distinct and reconcile the reference explicitly.

**Recomputed:** The clustered standard errors use the appropriate equal-window sandwich estimator,

\[
\operatorname{SE}(\bar x)=
\frac{\sqrt{\frac{G}{G-1}\sum_g
[\sum_{i\in g}(x_i-\bar x)]^2}}{N}.
\]

I independently reproduced the game, paired-index and unordered-matchup errors. The pilot contains 4,937 contributing games, 2,495 seed indices and 195 matchups. Use matchup clustering for the later agreed gate. Game clusters alone do not capture the shared seat-arm seeds.

**Read and inferred:** The placebo faithfully implements the agreed within-S shuffle. It moves both rolls together, preserves the window’s S and teacher prior, and evaluates against the original opposite roll. Identity permutations are legitimate. I found 84.68% of draws moved an index. A negative expected gain is plausible when the teacher already favors good options.

It is **not movement-matched**. At .025 its TV is .2219 versus .1843 for the genuine target, and at .05 it is .1255 versus .1106. Retain the agreed placebo and report this difference when interpreting the fit comparison. A second shuffle seed would be a useful sensitivity check.

### 6. What do the tests establish?

**Read and recomputed:** I counted **52 tests**, comprising 15 join, 20 target and 17 loader tests. I ran 39 directly through pytest and another seven loader tests directly with the real embedding table. All 46 passed.

The tests establish the historical wrong-window regression, prefix handling for a clean census cutoff, the retry rule, basic stream separation and folds, hand-calculated tilt arithmetic, several collision cases, masked candidates, cross-roll gain, KL/TV, shuffling and clustered errors.

**Cheapest additions, in order:**

1. Use fixture decisions 243 and 245 to assert zero forced choice loss and retained conditional target supervision.
2. Add an identity candidate whose first option is void and second valid, plus Grist’s duplicate host/key case and a nonzero `scan_mis`.
3. Remove `decks` from a held-out fixture outcome and assert zero admitted training examples.
4. Duplicate a seed and a search row, and remove an internal census ask before a cap.
5. Exercise uneven multiworker shards across two complete passes, checking exact coverage and seeded reproducibility.
6. Add scalar/batch parity with nonfinite Q and an automated offline serving-parity test for both seats.
7. Add a tiny Phase 0 table test that checks fired, floor, pass directions and the two distinct top-change definitions.

### 7. Will it scale?

**Read:** `lookahead_join.py:114–197,215–256` streams the large worker files to build byte offsets, then reads game-sized ranges. It retains metadata proportional to the worker’s games and the run’s outcomes. `dose_pass` accumulates compact per-window scalar arrays. Neither is an unbounded trajectory cache.

The underlying `TrajectoryStore` does read its complete `index.jsonl` and `games.jsonl` metadata at `anvil/store/trajectories.py:164–185`. The observation data itself is indexed and read by frame. The current metadata files are small.

**Recomputed:** In a one-process sample, retaining another 1,500 tilted examples grew RSS by approximately 93 MiB. The shuffle buffers are **per worker**. Their defaults permit 196,608 buffered examples across the three streams.

**Inferred:** A rough extrapolation at the measured tilted-example size is around 12 GiB of example storage, before worker runtimes, prefetched batches, model memory and allocator overhead. Actual anchor examples differ in size. The design is bounded and likely viable at the requested game count, but the startup memory and time are substantial. I would measure peak RSS and time to first complete batch with smaller buffers before selecting defaults.

The searched streams independently index and decode the same files each pass. That is a throughput cost worth measuring before introducing a cache. The extra tranche scales the compact metadata and epoch duration, while the fixed buffers bound the main resident cost.

### 8. Final landing recommendation

**Inferred:** Keep the join and numerical target implementation. Before using this path for the disposable fits, fix conditional-factor retention, split integrity, reissue handling and tilted-window coverage. Before using identity data, settle the served-option rule and test the actual fork output. Complete the reconciliation and preserve the metadata needed by the later evaluator.

I would **accept Phase 0’s historical gain and movement measurements as diagnostics**, with the top-change definition caveat. The current loader needs correction before its training results can support the pilot’s decision lines.

## What I could not check

- **Test execution:** The sandbox denied pytest’s temporary fixture writes, and the escalation request failed. Six fixture-dependent tests therefore remain unexecuted. I inspected their source and exercised several equivalent checks against existing data.
- **Serving:** My comparison used the real checkpoint through offline CPU inference. I did not start a server, run GPU inference, or test optimizer identity.
- **Identity generation:** I inspected the pending fork source and tested synthetic identity rows. I did not have actual generated identity trajectories.
- **Scale:** I did not run the full multiprocess training loader, exhaust all anchor observation frames, or regenerate the full teacher dose sweep. The full join was recomputed from raw games. The aggregate dose statistics were recomputed from the saved arrays and independently checked against raw-game inference on the sample.

All work was read-only. No repository files were changed, and no games, model servers or managed runs were launched.