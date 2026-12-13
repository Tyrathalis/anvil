# GPT's review of the lookahead pilot's first draft (2026-12-13)

**Doc status:** historical · an external review (Astra, through Codex with read-only command access), filed as received below the rule; the check table above it is the supervising session's.

The user asked 12-13 for each piece of the next steps to be reviewed by Astra and Neon. The brief is `data/runs/gpt-2026-12-13-lookahead-plan/brief.md`; the review ran 10:12 to 10:25 under limits for the live head-to-head read (no GPU, 8 threads). It reviews the first draft of [v2-lookahead-pilot.md](../design/v2-lookahead-pilot.md) (commit `0a0cf20`); the second draft answers it.

## What this session checked

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | The search identifies an option by its display string cut to 60 characters and forces the first match, so options that print alike are not told apart: 26.1% of usable windows hold a collision and 310 of 6,161 applied non-pass choices (5.0%) played a different card. | Read the named example, `la405pinarm-s0…/workers/inv-0000/labels.jsonl` line 655: four `Play land` options, three with one value on both rolls, `act_o` 5. The counts are not recomputed. | **Confirmed in kind.** The second draft tilts only options with a unique label. The fault in the fork is a new registry item. Neon did not see it. |
| 2 | The 12-05 search was two-stage (`-searchsurf`), and the draft's target omits the second stage. | The flags are in `data/runs/m13-la405-pin/run.log` line 1. | **Agreed.** Neon finds the same and would drop the stage; Astra would keep the recipe and teach first-stage values. The second draft follows Neon and lists the choice as open. |
| 3 | The pass line can reward damage to the control, and the head-to-head rule changes the question. | Arithmetic. | **Agreed.** The second draft compares with unchanged `iter-405` and keeps the head to head beside the lines. |
| 4 | The temperature criterion cannot identify the weight, and matching sampled actions is a poor sole objective. | Not recomputed; Neon's independent table agrees within errors. | **Taken**, with Astra's mass-keeping target and mixing weight. |
| 5 | An identical-weight imitation control has a special null: zero gradient. | Read `model.py:107`, `scorer_distill.py:270`. | **Agreed.** The switched-off trainer is checked as an identity and is not fitted as an arm. |
| 6 | Extending the scorer's trainer needs more than a change of student class. | Read `scorer_loss.py:138`, `scorer_distill.py:262,368`, `search_join.py:374-389`. | **Confirmed** for those read; on the build list. |
| 7 | The held-out split is four deck pairs at five games a pair, and ten leaking pairs at the trainer's default of two. | Read `scorer_distill.py:120,262`; the pair counts are not recomputed. | **Taken.** The second draft uses a fold of 20 pairs by deck identity. |
| 8 | The budget sums to 18 hours, and one promised read cannot be produced. | Arithmetic. | **Confirmed.** Corrected. |
| — | A fail line that excludes +1.0pp (near +0.06pp), and one fixed extension. | — | The extension is taken. The fail stays at +0.3pp, written as a decision to put the recipe aside; open for the user. |
| — | An offline placebo with shuffled option values. | — | **Taken** as the control's stand-in. |
| — | Keep the same-seed plain games in both fits as anchors. | — | Not taken (Neon's finding 2); open for the user. |

---

# Independent review of the lookahead-distillation pilot

**Verdict — revise the plan before agreeing to the launch.** The central experiment is worth running. Starting from `iter-405`'s own weights, serving without the carry, and comparing two otherwise identical fits is the right way to investigate this training signal. I found a defect in the identity of the options being valued, a mismatch between the lookahead that earned the lift and the proposed training target, and a decision rule that can declare success even when the resulting network is weaker than `iter-405`. All three are fixable before launch. The historical lift stands. There is enough data for a serious pilot, though considerably less usable supervision than the headline window count suggests. I would fund a short offline feasibility check first, then the controlled pilot with revised lines.

Throughout this report, **read** means a finding from the repository or run records, **recomputed** means I independently calculated it from the files, and **inferred** means my interpretation or recommendation. Unless specified otherwise, ± denotes one standard error. Counts are exact counts of the files examined.

## Ranked findings

### 1. The search sometimes values a different option from the one the trainer would credit

**A defect. Fix before fitting.**

The search identifies the option to force by its display string. The network identifies it by its entity row and normalized ability string. Those are different identities.

**Read.** In the pinned Forge fork:

- `AnvilRun.java:2473–2484` constructs the search candidate list from `Census.str(sa)`.
- `Census.java:252–258` truncates that string to 60 characters.
- `SearchDirective.java:161–177` forces the **first** matching option on a copy.
- `SearchDirective.java:392–409` likewise identifies the natural pick by its first matching string.
- `PlayerControllerAnvil.java:457–486` takes the first matching option again when applying the search's choice on the mainline.
- `anvil/bridge/featurize.py:325–347` preserves distinct host rows when constructing the network's candidates.

A particularly consequential collision is `Play land`.

**Recomputed.** I streamed both 12-05 arms' observations and labels, ran `search_join.match_rows`, reconstructed the encoder's entity groups using `visible_to` and `_dedup_key`, and compared the sampled option with the actual forced decision.

| Check across the completed arms | Count |
|---|---:|
| Matched, nonvoid-game windows with at least two distinct candidates valued on both rolls | 98,281 |
| Of those, a valued display label collides across distinct network candidates | 25,604 (26.1%) |
| Of those collisions, windows involving `Play land` | 22,473 |
| Successfully applied non-pass search choices | 6,161 |
| Forced host differs from the indexed option's host | 354 |
| Difference survives the encoder's entity grouping | **310 (5.0% of applied non-pass choices)** |

All 6,161 forced decisions matched the first display-label match's entity group.

One reproducible example is `data/runs/la405pinarm-s0-20261205-203953/workers/inv-0000/labels.jsonl:655`, game 17, search window 14. The sampled option `act_o=5` maps to **Raffine's Tower**, entity 59, in decision 255. Forced decision 256 plays **Breeding Pool**, entity 9. Both render as `Play land`.

This is a search-level problem. A successful row join cannot repair it. It also affects rankings of options that were never applied.

**What I would do.** For this pilot, keep the existing pin and exclude ambiguous option labels from the tilt. Preserve the frozen teacher's mass on them. Require a unique mapping on the natural and applied choices for diagnostics about those choices. Count every exclusion. A conservative exclusion of every repeated label still leaves **91,256** usable windows in the historical arms.

A proper engine fix would give the directive a stable option identity across the copy and mainline. That would change what search does and would require its own fidelity work and a new lift measurement. It need not delay the conservative pilot.

### 2. The proposed target omits part of the intervention that earned +2.32pp

**A defect in the description and the scope of the conclusion.**

The draft's lines 10, 25 and 39 describe a one-stage option comparison. The historical search used a two-stage decision.

**Read.** `data/runs/m13-la405-pin/run.log:1` includes:

```
-searchrolls 2 -searchsurf 2 -searchsurfcap 8
-searchact 0.10 -searchtemp 0.025
-searchactkinds entity_one,entity_set,mode
-searchalloc 0.01855 -searchfloor 0.1
```

`AnvilRun.java:2218–2240,2599–2648` expands follow-up answers. `SearchDirective.java:381–448,541–565,622–630` first samples an answer where its advantage clears the bar, substitutes its value into the option's value, and then makes the priority decision. The row can contain `sub`, `lifted`, and `ans` as well as `opts`.

**Recomputed from all search rows:**

| Event | Windows |
|---|---:|
| At least one expanded surface | 47,662 |
| `lifted` values recorded | 1,002 |
| Priority rule fired where the raw first-ply margin would have stayed below the bar | 170 |
| Priority rule stayed off where the raw first-ply margin would have cleared the bar | 79 |
| Answer override selected without the priority rule firing | 258 |
| Applied priority changes on lifted rows whose raw selected value was no better than the natural value | 95 |

The last two counts are particularly relevant. The draft would anchor some decisions that lookahead changed, and on some acted windows it would teach a ranking opposed to the applied decision.

**Inferred.** These counts do not establish the share of the winrate lift due to surface acting. An infrequent intervention can carry a large fraction of a result this small. The scorer pilot's confirmation defect is a recent demonstration.

**What I would do.** Choose explicitly between two questions.

1. **My preference for this pilot:** Does the first-ply priority ranking improve network-alone strength? Keep the historical lookahead recipe for generation and its lift read, use raw first-ply values, and describe the target as a deliberately partial transfer of that recipe. Report the lifted rows separately.
2. If the intended claim is specifically that the serving intervention transfers, establish a priority-only serving lift with surface acting disabled, or teach the relevant conditional answers as well as the choice. A priority-only generation would be a clean first experiment, and its cost should be measured again.

I would not substitute the `lifted` array indiscriminately while continuing to anchor the follow-up answer. That credits an option with a continuation the student is being trained to avoid.

### 3. The pass line can reward damage to the control, and the head-to-head rule changes the question

**A defect in the decision rule.**

The draft's lines 58–64 allow the following result.

| Paired comparison | Hypothetical result |
|---|---:|
| Control minus unchanged teacher | −1.40 ± 0.47pp |
| Treatment minus control | +1.10 ± 0.47pp |
| Treatment minus unchanged teacher | −0.30pp |

The third difference is the arithmetic contrast on common games. Its standard error must be calculated directly from those games.

The draft calls this a pass with a flag. It would choose the engine first on evidence that its treatment rescued part of the control's regression. It would have shown an incremental effect of the target, but no improvement over the network the pilot started with.

There is a second problem. A result of +0.31pp against the heuristic can pass via a head-to-head win. A result of +0.29pp cannot. They are separated by about 0.04 of the assumed standard error. And a direct pass can survive a decisive head-to-head loss.

**Read.** `scripts/paired_arms.py:48–52,69–90` measures a difference against a fixed opponent. `scripts/h2h_read.py:51–104` measures score against another trained policy, averages the two seatings by game index, and scores caps differently. They estimate different quantities. `docs/standing-rules.md:15–18` explicitly requires the gate and its instrument to share a scale.

**What I would do.** Require evidence of improvement over both the matched control and the unchanged teacher. Keep the head to head as an independent generality check. Give it no power to turn an unclear primary result into a pass. My proposed lines are below.

### 4. The proposed temperature criterion cannot identify the weight, and matching sampled actions is a poor sole objective

**A defect in specification, with a measurable tradeoff.**

The applied choice was sampled from an option-value softmax after a margin test. The proposed target multiplies a possibly very sharp policy prior by an exponential tilt. Its top choice need not be the search's sampled choice, even with perfect values.

For two valued options \(a,b\), the target prefers \(a\) when

\[
Q_a-Q_b > T\log\frac{\pi_0(b)}{\pi_0(a)}.
\]

A low-prior option can clear the acting bar by a wide margin and still fail this test. Multiplying the resulting KL loss by a scalar weight does not change its target's argmax at all.

**Recomputed.** I loaded `iter-405` on CPU with the merged M13 ability table and evaluated its offline, no-carry prior on a reproducible sample of the historical games. I sampled 200 of the 2,500 paired indices with `random.Random(405)`, using both seats. I retained complete, unique-label rankings with an unambiguous candidate reconstruction and matching candidate counts. This is a diagnostic subset, not a population estimate of all search windows.

| Temperature | Tilt's top matches applied choice, 349 eligible changes | Tilt changes teacher's top elsewhere, 4,860 windows |
|---:|---:|---:|
| 0.010 | 65.3 ± 2.9% | 26.6 ± 1.3% |
| 0.025 | 55.9 ± 2.9% | 15.1 ± 0.8% |
| 0.050 | 38.4 ± 2.9% | 9.2 ± 0.6% |
| 0.100 | 23.2 ± 2.7% | 5.2 ± 0.5% |

Errors are clustered by paired game index. The historical natural decisions used carry-on serving, whereas the recomputed prior uses the proposed offline serving. That limitation matters.

The unchanged teacher's top matched only 2.6 ± 0.9% of these applied changes. At \(T=0.025\), the average total variation from the teacher was 0.512 ± 0.019 on the broader applied-change subset, and 0.135 ± 0.004 elsewhere.

**Inferred.** The intervention has ample scope to move the policy. It also moves many more unacted choices than acted choices. A temperature selected for maximum acted agreement could produce an excessive intervention on the majority of the data.

**What I would do.** Select temperature against independent-roll evidence and a bound on unwanted change. Specify the weight separately as a mixture with the original distribution, or as an explicitly normalized loss coefficient. Check actual gradient and policy movement in a short fit.

### 5. An identical-weight imitation control has a special null hypothesis

**A design issue that substantially affects the interpretation of line 5.**

At initialization, a deterministic student identical to the frozen teacher minimizes its own imitation loss. The ideal gradient is zero. There is no ordinary imitation deficit to close.

**Read.** `anvil/policy/model.py:107` sets dropout to zero. `scorer_distill.py:329–351,386–409` uses AdamW, configurable weight decay, mixed precision and optimizer state restoration through `--init`. The default weight decay is 0.01.

**Inferred.** A moving control could reveal optimizer decay, numerical effects, mismatched masks, unequal inputs, an incorrectly restored optimizer or an implementation defect. Calling a large regression the normal cost of fine-tuning would be premature.

**What I would do.**

- Initialize both students from model weights alone, with fresh identical optimizer states.
- Use zero weight decay initially, unless there is a specific reason to study decay.
- Check loss, gradient, parameter displacement and served decisions at step zero and after the first control steps.
- Match minibatches, masks, training order, optimizer schedule and checkpoint selection.
- If the control is effectively identical after fitting, establish that directly. It is a useful negative control. A large or unexplained control loss invalidates the clean transfer claim.

The unchanged teacher evaluation is already in the draft's budget. Compute treatment minus teacher directly on the same triplets.

### 6. Extending the scorer trainer requires substantially more than switching the student class

**A build omission with a real risk of silent failure.**

**Read.**

- `scorer_loss.py:88–108,138–142` only enters its combat loss when the student exposes `atk_n_logits`. `AnvilNet` provides `atk_logits`, `cmb_count_logits`, `blk_logits` and the defender outputs instead (`model.py:762–807`). A straightforward substitution silently omits combat anchoring.
- `scorer_distill.py:93–106,132–138` has a trainer-specific `confirmTrigger` mapping and ability-table loading that must survive the extension.
- `scorer_distill.py:343–378` restores optimizer and step through `--init`, then writes a scorer-specific checkpoint configuration.
- `dataset.py:510–575` does not in general exclude forced search decisions. The target and X labels depend on the recorded chosen candidate (`dataset.py:698–746`).
- `server.py:735–741` masks pass on a forbid-decline request. The offline loader needs appropriate treatment of that request.
- `search_join.py:374–400` explicitly excludes fired rows and takes the best value for collapsed options.
- `rl.py:114–139` uses the **current** policy, detached, renormalizes over the valued subset, and caps the KL. That is a different loss from the draft's frozen-teacher, full-distribution target.

The old `search_distill.py` also names the stale ability table at line 55, as the draft says.

**What I would add to the build list.** A dedicated, tested Anvil-to-Anvil factor loss, a checkpoint round-trip test, a search-row-to-network-candidate audit, and an actual served-choice coverage test. Match the natural full-option decision, distinguish discarded attempts and veto retries, and use forced decisions for the appropriate conditional factors without creating an ordinary pass-versus-cast training example from a forced ask.

An exact agreement test on the unchanged network should include combat, confirmations, surfaces, target masks, X and both seats. Otherwise the experiment risks repeating the scorer pilot's first round.

### 7. The held-out split is much smaller than it sounds

**A specification problem.**

`scorer_distill.py:120–121` holds out `(g // games_per_pair) % 50 == 0`. Its default is two games per pair (`:262`). The proposed generation uses five.

**Recomputed from the actual `games.jsonl` deck identities.** There are 200 distinct ordered deck pairings in the historical schedule. The 2,500 indices per seating cycle over them.

| Split applied to that schedule | Distinct held-out deck pairs | Also in training |
|---|---:|---:|
| Trainer default, two games per pair | 10 | 10 |
| Correct five games per pair | 4 | 0 |

Four deck pairs are a poor basis for selecting a learning rate or distinguishing two nearby schedules. In particular, having two seats and paired plain games does not create additional independent held-out matchups.

**What I would do.** Hash actual deck-pair identities, keep both seats and both versions of each seed in the same fold, and use a larger development fold, for example 20 of the 200 pairs. Report the result by matchup and by game, with an out-of-fold check if the decision is close. Freeze the recipe before a final fit. Name the benchmark accurately as generalization to new seeds on this pool and schedule.

### 8. The budget is understated, and one promised diagnostic cannot be produced from the proposed games

**Two concrete errors.**

The arithmetic in draft line 54 is:

\[
6+2+6.3+3.7=\mathbf{18.0\ hours}.
\]

At the component level, \(4.9+1.05+2+6.3+3.7=17.95\) hours.

The exposure split in line 70 requires the teacher's lookahead decisions on the treatment/control evaluation seeds. Those are disjoint from the generation seeds, and no searched evaluation games are budgeted.

**What I would do.** Remove that split from the promised evaluation, or pay for a separately specified searched subsample. A held-out label diagnostic can instead measure where the fitted policy moves, and a fixed-reference comparison can describe the historical lift's exposure. Neither substitutes for a causal decomposition of the new strength gain.

---

## Answers to the eight questions

### 1. Are the facts in “What is known” right?

**Mostly, with two material corrections.** The planner caution is obsolete, and the acting rule is incomplete.

#### The lift and the pin

I streamed the three pairs of arm directories named in the brief with `.venv/bin/python -B`, using `anvil.evals.game_score.game_score` and matching `(seat, i)`. I checked seeds, deck lists and profiles, and reproduced the paired sample variance used in `scripts/paired_arms.py`. I did not invoke that script directly because it reads the complete game file into memory.

| Recomputed comparison | Pairs | Up / down | Difference |
|---|---:|---:|---:|
| Historical lookahead minus plain, carry on | 4,997 | 435 / 319 | **+2.321 ± 0.549pp** |
| Same comparison, caps scored half | 4,997 | 448 / 322 | +2.381 ± 0.542pp |
| Plain no-carry minus plain carry-on | 5,000 | 319 / 330 | −0.220 ± 0.510pp |

For caps scored half, the up/down counts include half-point changes. The primary lookahead arm has 3,105 wins, 1,862 losses, 30 caps and three voids. The network-alone carry-on arm has 2,991 wins, 1,984 losses and 25 caps.

The two seatings reuse the same 2,500 seeded games. Clustering the historical lift by seed gives **±0.558pp**, close to the published ±0.549pp. Clustering across the 200 deck pairings gives ±0.613pp as an exploratory measure of sensitivity to matchup sampling.

The result agrees with `m13-running-record.md:627–629` and `m13-la405-pin/run.log:489–496`.

**Read and checked.** `git -C ../forge rev-parse HEAD` returned `2d10c8b3694c563fa5ac0b78715826c15e95b9e8`. The diff from `24598437de` affects three files, with the relevant changes confined to the forced-branch machinery. `docs/design/fork-lineage.md:30` records the 500/500 non-forcebranch proof and its scope.

I accept the historical lift on the current pin under the project's boundary rule. The new jar has no independent 5,000-game replication of this exact searched serving in my evidence. The draft's categorical claim about every game overstates what a finite fidelity proof establishes.

#### Search volume and acting

**Recomputed.** I streamed each completed worker's `labels.jsonl`, distinguishing `ev:alloc` skips, `ev:search`, the presence of `p`, `by`, `applied`, `alloc.by`, and the answer stage.

| Historical measurement | Result |
|---|---:|
| Allocation skips | 111,560 |
| Search rows | 110,214 |
| Fraction searched among recorded allocation decisions | 49.70% |
| Search rows per game | 22.04 ± 0.28 |
| Searched by head / exploration floor | 97,833 / 12,381 |
| Priority rule fired | 7,886, or 7.16 ± 0.14% of search rows |
| Sampled natural again | 31 |
| Sampled option failed to apply | 31 |
| Applied a non-pass change | 6,161 |
| Applied a pass | 1,663 |
| Total applied priority changes | 7,824, or 7.10 ± 0.14% |
| Games with at least one applied priority change | 2,531 of 5,000 |

Rate standard errors use game-index clusters, including both seatings. The draft's worker sample is correct. I reproduced 584 searches, 35 firings, 29 non-pass changes and six passes in seat 0, `inv-0000`.

The worker logs report zero leaks over 110,215 monitored searches in aggregate. There is one fewer completed search row. One completed search row also failed the offline join. These are small discrepancies worth retaining in the accounting.

The search determinizes the opponent's hand and both libraries, approximating revealed hand cards as unknown (`AnvilRun.java:2651–2667`). Rolls are paired across options. A void first roll can suppress the second. A terminal result can replace a value leaf. At an ordinary leaf the head scores the bridged seat's next quiet priority window. A search row contains much more than the draft's abbreviated list, and the network prior indeed has to be reconstructed.

#### Does the heuristic plan the option?

**No, on this bridged recipe.** ADR-0114 explicitly revisits and corrects ADR-0111's explanation (`ADR-0114-m12-route-b-rescoped-void-rescue.md:19–42`). The pinned `PlayerControllerAnvil.java:489–496,639–676` executes a single-option, forbid-decline network CastPlan. The unbridged controller and the separately flagged rescue instrument have heuristic paths. `AnvilRun.java:2074–2077,2569–2575` distinguishes rescue from ordinary search.

The specific hypothesized contribution of the heuristic's forced-option planner to these ordinary bridged values is therefore **zero by construction**. That does not measure the contribution of other heuristic-controlled decisions in Forge.

For context, the old rescue experiment found an improvement clearing the bar on 80 of 10,597 searched windows, 0.8%, under a different checkpoint and recipe (`ADR-0114:113–137`). It neither supplied the historical lift nor bounds that lift's current composition.

#### Cost

**Recomputed from the three queue-level `tail.json` files** in the respective seat-0 directories, each covering 5,000 games.

| Serving | Queue wall time | Mean worker game time |
|---|---:|---:|
| Lookahead, carry on | 17,456.9 s = 4.85 h | 75.43 ± 1.48 s |
| Plain, carry on | 3,700.6 s = 1.03 h | 16.67 ± 0.12 s |
| Plain, no carry | 3,241.5 s = 0.90 h | 14.58 ± 0.13 s |

The worker-time errors are descriptive game-level standard errors. Each wall timing is one observed run, with no independent run-level uncertainty estimate. The historical wall ratio is **4.72×**. The searched run took a further 1,537 seconds after 95% of the games were complete. The draft's estimate is reasonable for the old serving, with meaningful tail risk.

### 2. Is it a sound test of the question?

**Yes for a narrower, useful question.**

The matched comparison isolates the effect of changing the training target on a common dataset, conditional on the chosen teacher, allocation policy, generator, temperature, weight and optimization schedule. It fits the v2 sketch's one-source interface (`v2-value-architecture-sketch.md:149–157`).

It does not establish that:

- The source reproduces the whole serving-time improvement.
- The engine is providing independent estimates of winning probability. Much of the evaluation comes from the same checkpoint's value head.
- Every searched state is representative of the states a trained, unsearched network will visit.
- Another lookahead horizon, a larger rollout budget or paired engine outcomes would have the same result.
- This source is superior to the outcome and critic sources under matched costs.

The allocation head also selects the supervision. A head-selected window and a random floor window represent different populations. I would use the recipe's actual searched distribution for the primary fit, report head and floor separately, and use inverse selection weights only for diagnostics that claim to describe the entire eligible population.

**There is positive evidence for extending beyond acted windows.** The omitted historical result most relevant here is `m13-prescoping-measurements.md:137–152`.

| Earlier `iter-405` ranking check | Windows | Within-window slope against four-roll end outcomes |
|---|---:|---:|
| Below acting bar | 2,264 | +0.351 ± 0.073 |
| Margin zero | 1,077 | +0.364 ± 0.090 |
| At or above acting bar | 163 | −0.061 ± 0.110 |

These are recorded bootstrap errors over games. The acted result is imprecise. The below-bar result is evidence that some ranking information exists away from the overrides. Even there, the recorded top-pick gain was only +0.005 ± 0.004 in win probability.

I prefer training on **all reliably valued, identifiable rankings**, with an anchor. ADR-0111's first fit had no anchor on most windows, and another had a broken join. Its corrected aggressive fits still lost 7.3 ± 2.1 to 9.2 ± 2.0pp. The gentler −0.7 ± 1.9pp fit changed temperature and added the void term as well as changing weight (`ADR-0111:153–162,193–199`). It is not a clean weight ablation. Its policy target was a value softmax, unlike the proposed prior tilt (`search_distill.py:351–385`).

### 3. Is `--no-carry` right?

**Yes. Keep it everywhere in this pilot.**

I reproduced the plain serving difference of −0.22 ± 0.51pp and the fact that the two servings agree on winner and turn count in only 2,557 of 5,000 games. Similar aggregate strength does not make them interchangeable.

**Read.** `server.py:449–466,564–570,720–733` shows what the flag disables. The option and schedule pathways change what is fed into the network, including schedule processing on eligible wire sessions. Both seat-routed backends receive the common serving arguments (`:1601–1643`). The drill backend is separate and is unnecessary here.

The allocation and value queries themselves use fresh priority examples directly, without the normal carry injection (`server.py:661–692`). Disabling carry leaves both heads available.

**Recomputed from `last.pt` on CPU.** The checkpoint at step 984387 carries `alloc_fit.tau=0.01855`, floor 0.1, fitted recall 0.9227 and window share 0.4648 on its 4,000-row calibration sample. `train/search_join.json:13–30` agrees. The earlier `train/config.json:1876–1894` contains the previous fit's threshold of 0.02887. Use the checkpoint.

Historical head and floor firings were 7,805 and 81. Weighting floor firings by ten, as `search_join.py:403–416` prescribes, gives an estimated population recall of **90.6%** for the old search, based on only 81 observed floor positives. That estimate is sensitive to the floor sample.

Keep 0.01855 fixed for the replication. Measure its new coverage, weighted recall, firing rate, copy failures and leaf distribution. The no-carry policy can change the states and continuations even though the two peek paths remain unchanged. Recalibrating after seeing the new lift would define a different experiment.

### 4. Are 5,000 searched games enough? Should the games be shared?

**Enough to justify a pilot, subject to the offline check.** They do not guarantee detectable learning.

The complete historical accounting is as follows.

| Recomputed supervision check | Count |
|---|---:|
| Raw search rows | 110,214 |
| Pass-only search rows | 7,677 |
| At least two wire options with any values | 98,310 |
| At least two wire options with two values each | 98,305 |
| Matched, nonvoid, two distinct network candidates with two values | 98,281 |
| Same, dropping every repeated display label from consideration | **91,256** |
| Of these, fired / did not fire | 7,667 / 83,589 |
| Unique-label top strictly beats every alternative on both rolls | 71,434 |
| Same, with at least 0.025 advantage on each roll | 36,016 |

The final two rows are descriptive reliability screens, not validated thresholds.

There were 625,406 option records including pass. Of them, 113,362 had no value, 64 had only one, and 511,980 had both. `no_shape_fit` accounts for 100,998 of the unvalued records. The raw wire coverage loss is substantial.

#### Roll noise

For an option pair, let \(d_1,d_2\) be their within-roll value differences. The sample standard error of their mean using two rolls is \(|d_1-d_2|/2\). Pairing matters because the options share a determinization.

**Recomputed.** On 5,839 applied changes with unambiguous natural and applied display labels and both rolls valued:

- Mean raw advantage was **0.1464 ± 0.0014**.
- Mean estimated within-pair standard error was **0.0223 ± 0.0008**.
- Both rolls favored the change on **94.5 ± 0.3%**.
- Both independently cleared 0.10 on **70.7 ± 0.7%**.
- The mean raw advantage was nonpositive on 95 of the 5,839.

Errors on these aggregate statistics are clustered by seeded game index. This is a selected population. Selection on the same two estimates biases favorable comparisons upward. The estimated noise also omits common value-head error, copy fidelity error and mistaken option identities. Two identical values are especially weak evidence of certainty when the same evaluator scores very similar states.

I would require a split-roll check across **all** reliable rankings, including the unacted majority. The historical end-rollout slope is better evidence of outcome validity than a small two-roll spread.

#### Sharing the games

Using generation for the lift re-read is sound. It is a prospective comparison of two frozen teacher servings. Fit only after the result clears the preregistered generation rule, and reserve separate evaluation seeds for all trained networks. The lift is conditional evidence for proceeding, and should not be used to tune the loss after inspecting its wins.

I would include the plain games in both fits. They provide anchors on the deployment distribution before the fitted network has moved. Account for their extra anchor mass explicitly. Otherwise adding them can inadvertently halve the relative training dose.

The scorer pilot's third round supports caution here. It read −0.69 ± 0.67pp against the matched teacher, which I independently reproduced from the completed `promo-v3r-b96karm-*` games. The improvement over round two was +0.54 ± 0.66pp as recorded in `v2-scorer-pilot.md:89–93`. That leaves substantial uncertainty about the benefits of collecting student states. I would defer that second generation.

### 5. Are the lines and read sizes right?

#### Power of the draft's paired rules

**Recomputed** with a normal approximation, treating the assumed standard error \(s=0.47\)pp as fixed:

\[
P(\mathrm{pass})=\Phi((\delta-1.0)/s),\qquad
P(\mathrm{fail})=\Phi((0.3-\delta)/s).
\]

| True paired gain | Direct pass | Unclear before H2H | Fail |
|---:|---:|---:|---:|
| 0.00pp | 1.7% | 24.5% | 73.8% |
| +0.30pp | 6.8% | 43.2% | 50.0% |
| +0.50pp | 14.4% | 52.1% | 33.5% |
| +0.65pp | 22.8% | 54.4% | 22.8% |
| +1.00pp | 50.0% | 43.2% | 6.8% |
| +1.20pp | 66.5% | 30.7% | 2.8% |

The draft's headline calculations are correct for the **direct paired decision**. Its statement that a result between the lines mostly lands in line 4 holds near the midpoint, but not throughout that interval.

I checked the assumed error against completed on-disk subsamples. For the round-three scorer versus no-carry teacher, the four approximately 1,250-game quarters have paired standard errors of 1.42, 1.26, 1.34 and 1.31pp. The halves give 0.95 and 0.94pp, the complete 4,999 pairs give 0.667pp. Scaling that result to 10,000 gives 0.472pp. The historical searched comparison instead scales to about 0.388pp. The actual treatment/control covariance is unknown.

For the earlier, completed `h2h-ns177pin-ctl` read, I reproduced the index-clustered 0.47395 ± 0.00397 score across 5,000 indices. The half-sample errors were 0.573 and 0.549pp. Thus 5,000 games per seating is a credible H2H size. At 0.397pp standard error, a \(t\ge2\) criterion has approximately 70% power for a true +1pp H2H edge, and only 23% for +0.5pp. These projections condition on a variance from another pair of networks.

#### The second chance

Under independent null results on both instruments, line 4 raises the null pass probability from 1.67% to approximately

\[
1.67\%+24.50\%\times2.275\%=2.23\%.
\]

The numerical increase is modest under those assumptions. The larger problem is that nothing requires the two true effects to agree. If the heuristic effect is zero but the treatment has a 50% chance of clearing the H2H criterion, the overall pass probability is about **13.9%**. That can be useful evidence about a particular opponent while failing the original transfer question.

#### My proposed lines

These are engineering recommendations to agree before launch. Let \(D\) be treatment minus control, \(B\) treatment minus unchanged teacher and \(C\) control minus unchanged teacher on the same paired games. Let \(s_D,s_B,s_C\) be their directly calculated clustered standard errors.

| Line | Proposed decision |
|---|---|
| 1. Demonstrable object | Proceed if the positive no-carry lift has \(t\ge2\) and the generation passes integrity checks. Otherwise stop as **lift unconfirmed at this size**. |
| 2. Pass | \(D\ge1.0\)pp, \(D-2s_D>0\), and \(B-2s_B>0\). Control integrity must be satisfactory. |
| 3. Fail for the funded objective | \(D+2s_D<1.0\)pp. The experiment excludes the intended useful gain at this budget. Separately identify a harmful result when \(D+2s_D<0\). |
| 4. Inconclusive | Everything else. H2H is reported separately, with a decisive contrary result requiring discussion before a charter commitment. |
| 5. Control integrity | A regression \(C\le-1.0\)pp with \(t\le-2\), or an unexplained failure of the control identity checks, suspends the transfer verdict pending diagnosis. |

Under the assumed 0.47pp error, the proposed fail boundary is about +0.06pp. This sacrifices some inexpensive negative decisions. If the owner wants a faster resource-allocation rule, retaining the draft's +0.3pp cutoff is defensible **as a decision to deprioritize this recipe**, with its false-fail probabilities printed beside it. A +0.29 ± 0.47pp result cannot exclude a practically useful gain near +1.2pp.

The no-object line also needs modest language. At the historical 0.55pp error, a true +1.2pp lift clears \(t\ge2\) only 57% of the time. A true +2.32pp lift clears it about 99% of the time. Failure can mean that a smaller lift was unresolved.

Ten thousand pairs are a reasonable screening budget. Approximately 17,800 pairs would give 80% power for a one-point effect against a \(t=2\) boundary, assuming the same variance scaling. A hard point-estimate threshold of +1.0pp always passes only half the time when truth is exactly +1.0pp, regardless of increasing precision.

I would also specify the extension rule now. An optional second look needs a fixed total sample or an explicit sequential testing rule. Repeated doubling until a result is welcome would defeat the preregistration.

### 6. How should temperature, weight, steps and learning rate be chosen?

Using 12-05 as development data is clean with respect to **genuinely fresh evaluation seeds**, provided no candidate fit is evaluated for strength there and the choices are frozen before the new reads. It is a carry-on, previously evaluated development set. The CPU results above show why its applied actions are imperfect supervision for the no-carry teacher.

Here is one procedure I would accept.

**A. Define the target exactly.** Let \(S\) be the identifiable, legal candidates with two valued rolls, and \(m=\sum_{i\in S}\pi_0(i)\). For the frozen, no-carry teacher \(\pi_0\),

\[
q_i =
\begin{cases}
m\displaystyle\frac{\pi_0(i)e^{Q_i/T}}
{\sum_{j\in S}\pi_0(j)e^{Q_j/T}}, & i\in S,\\[6pt]
\pi_0(i), & i\notin S.
\end{cases}
\]

If fewer than two candidates qualify, use \(\pi_0\). Define the treatment distribution as \((1-\alpha)\pi_0+\alpha q\), with the control using \(\alpha=0\). Minimize forward KL over the full legal distribution. This preserves unvalued mass and makes the strength parameter unambiguous.

**B. Choose an offline dose.** As a proposed grid, use \(T\in\{0.01,0.025,0.05,0.10\}\) and \(\alpha\in\{0.25,0.5,1\}\). Construct the preference from one roll, evaluate its expected advantage versus the teacher under the other roll, swap rolls and average. Cluster by game. Require positive cross-roll improvement and report:

- Change in pass mass and pass-versus-act decisions.
- Total variation and teacher KL by fired, unfired and floor strata.
- Behavior when the rolls disagree, and when the natural pick has a large teacher margin.
- Agreement with the applied choice and with the search's distribution where recorded.

Choose the gentlest dose within one standard error of the best cross-roll result, subject to preregistered drift limits. Treat this as a label-consistency check. It cannot establish winning strength.

**C. Choose a common fit schedule.** On a development split of actual deck identities, try a small fine-tuning grid, for example peak learning rates \(10^{-6},3\times10^{-6},10^{-5}\), identical initialization and batch size, and checkpoints at fractions of a pass and after one and two passes. Those are proposed settings, not measured optima.

Evaluate both students on the **same** held-out targets. On the intervention subset, measure how much of the initial frozen-teacher-to-target KL the treatment removes. On the untouched subset, measure how much teacher KL it introduces, including conditional factors. Use the earliest checkpoint within one standard error of the best held-out target improvement that satisfies the anchor and control checks. Apply the selected schedule unchanged to both arms.

Minimizing each arm's own aggregate divergence independently is unsound. The control begins at its optimum, the treatment begins away from its optimum, and the volume of untouched examples can hide complete failure to learn the new ranking.

**D. Freeze everything.** Record the teacher hash, ability table, splits, masks, loss normalization, selected dose, optimizer and checkpoint rule before strength evaluation. Do not select the best of several paired winrates.

### 7. What else is missing?

#### Required checks

| Stage | Check |
|---|---|
| Generation | Exact jar, server flags, checkpoint and ability-table hashes, full search configuration, seat assignments, allocation coverage, leak count, copy crashes and void reasons. |
| Join | Rows received, matched, ambiguous, dropped, valued candidates before and after grouping, natural and forced host agreement, re-asks and excluded priority examples. |
| Fit | Per-factor effective training counts, intervention mass, actual gradient size, control identity, teacher and student pass probabilities, and nonfinite updates. |
| Held out | Search-target progress by stratum, unmodified-factor fidelity, target/X fidelity conditional on changed choices, both directions of pass errors and repeated refusals counted once. |
| Serving | First-attempt and eventual mainline vetoes by reason, fallback counts, confirmation answers, caps, crashes, skipped games, ability coverage, tag parity and both seatings. |
| Strength | All three paired contrasts, both seed bases separately and pooled, alternate cap score, direct H2H with clustered error, and matchup concentration. |

Count actual served, nontrivial choices that reach a nonzero training term. The scorer trainer's `coverage()` at `scorer_distill.py:171–186` is insufficient on its own.

The ADR-0111 collapse deserves a real stop check before full evaluation. `search_distill.py:375–379` records pass mass going from 0.09 to 0.55 and a 46.7pp loss. I would predefine a pause for a large, unintended rise in pass mass on nonintervened real choices, a doubling of first-attempt vetoes on a sufficiently large diagnostic sample, or a substantial increase in caps. These are suggested integrity checks to calibrate in the shakedown. Hard outcome lines should remain separate from exploratory diagnosis.

There is also a source-specificity question. A matched off-switch control tests the impact of adding this target. It cannot distinguish useful ranking information from a generic effect of policy perturbation. A small offline placebo with shuffled option advantages within windows, matched for total target movement, is worthwhile. I would reserve a fully evaluated placebo arm for a promising result whose mechanism remains unclear.

#### Budget

The historical plain no-carry queue cost of 0.90 hours lowers the draft's 5,000-game plain allowance. If that throughput repeats, the three 10,000-game plain reads cost about 5.4 hours in total. The old H2H run `data/runs/m13-h2h-ns177-pin/run.log` ran from 12:29:40 to 16:12:52, supporting the 3.7-hour allowance on that serving.

Combining those observed timings with the unverified two-hour fit allowance gives approximately **16.9 hours**, before extra diagnostics and sizing. There is no measured no-carry searched generation cost or Anvil-to-Anvil fit throughput here. The scorer sizing fit achieved 5.4 steps/s and the larger fit 4.4 steps/s (`m13-running-record.md:1185,1224`). Neither establishes the proposed trainer's rate.

I would present **18 hours of nominal work with a separately priced shakedown and contingency**, then replace those estimates after measuring the actual pipeline. If the control proves identical to the base, a validated reuse of the base's evaluation could save a read. I would not assume that saving in advance.

#### The cheaper experiment I would do first

Use the stored 12-05 games for label auditing and a **disposable offline feasibility fit** on a subset, with no checkpoint carried into the registered pilot. This is a proposed change to the draft's current restriction on the historical games, so agree it before doing it.

First test whether the cleaned, tilted preferences have positive cross-roll value above the teacher. Then test whether a small Anvil fit learns those preferences on held-out games without a corresponding collapse on unmodified choices. Check the exact-control null simultaneously.

If the project wants to preserve the historical games strictly for target selection, use existing nonevaluation search stores or a small first tranche of the planned fresh generation for the fit instead. `docs/standing-rules.md:10,33,35` supports measuring reliability, small-scale learnability and anchored behavior before scaling.

The CPU target-motion check in this review has already established that the proposed tilt is substantial. The remaining cheap question is whether that movement is coherent and learnable. A failed answer could save most of the box budget.

### 8. My recommendation

I would run the following plan.

1. **Clean and validate the supervision.** Exclude ambiguous labels, define the exact probability-preserving tilt, and decide whether the pilot is testing first-ply priority values or the entire search intervention. Complete the offline feasibility check.
2. **Generate 5,000 paired searched and plain games without carry**, retaining the frozen threshold, merged ability table, matched fleet and fresh seed manifest. Confirm the lift and the usable supervision before fitting.
3. **Fit two identical Anvil networks from the teacher's weights** under a common schedule and data draw, with a verified imitation control. Keep the plain games as anchors.
4. **Read teacher, control and treatment on the same 10,000 fresh paired games.** Require a useful incremental gain and positive absolute improvement. Read 5,000 games per seating head to head as a separate check.
5. **Route the result narrowly.** A pass earns the engine source the first charter experiment. A negative result deprioritizes this particular two-roll, shallow-leaf, offline target. It does not settle every form of engine supervision.

The three changes that matter most are **correct option identity, a pass rule that protects absolute strength, and a measured target dose with a verified control**.

## What I could not check

- I did not generate new games, start a server, fit a model, or use the GPU. The no-carry searched lift, the speed of the proposed trainer and the trained policies' actual strength remain unmeasured.
- I did not independently reproduce the 500-game Forge fidelity proof. I checked its recorded scope and the pinned source diff.
- The option-identity audit establishes real mismatches. It cannot recover the correct counterfactual values of options the historical search failed to force.
- The CPU prior sample used the offline feature path with full candidate-count agreement and conservative exclusions. It does not establish exact numerical parity with batched GPU serving or estimate the effect of SGD.
- Two-roll consistency does not measure the value head's systematic errors. The earlier four-roll ranking result is useful historical evidence, with a different generation configuration.
- The proposed read sizes quantify game-level uncertainty conditional on fitted checkpoints. One fit per arm cannot establish training-seed stability. This matters given the checkpoint variation recorded in `ADR-0139:99`.
- I excluded the live scorer H2H files and the separate worktree changes from the review. I made no repository or data changes.

## Comparison with the earlier reviews

I recorded the independent findings before opening the three earlier reviews.

**Agreement.** The two evening reviews of 12-12 are right to recommend `iter-405`'s own weights, a matched imitation control, consistent serving, a fresh lift measurement and direct comparison of the resulting policies. I also agree with GPT's separation of coverage, fidelity and strength (`gpt-pilot-r2-review-2026-12-12.md:359–374`) and Neon's warning about repeated pass errors and asymmetric drift measurements (`neon-pilot-r2-review-2026-12-12.md:164–168`).

**Disagreement.** Neon's 12-10 proposal to fund a KL-anchored prior tilt is sound, but its +1.2/+0.5pp boundaries on a 5,000-game read are too coarse for a firm source-selection conclusion (`neon-gates-review-2026-12-10.md:209,231`). I would also keep H2H separate from the primary heuristic benchmark. The later one-source-at-a-time charter decision supersedes the earlier suggestion to combine the engine signal with policy gradient.

**Additional findings.** The 310 applied choices that resolve to a different network entity group, the two-stage search's mismatch with the raw training values, the four-matchup validation split, the silent omission of Anvil combat anchoring, and the measured sensitivity of the prior tilt to temperature materially change what needs to be agreed and built before this pilot launches.