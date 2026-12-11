# GPT review, 2026-12-11 (15:13): the project and the v2 design so far

**Doc status:** record · an independent review by GPT-6.3 Astra (through `codex exec` in a read-only sandbox: it ran read-only commands and wrote nothing), asked for by the user 12-11 as a first trial of a GPT review, with the launching session's check of its findings on top. Astra's report follows unedited below the rule. Its brief and log are in `data/runs/gpt-2026-12-11-v2/`.

## What was checked here

Astra ran from 15:01 to 15:13 (12 minutes, by the launching shell's clock), at Anvil `36eb5c9`. `git status` was clean afterwards in both checkouts. Run `v2-scorer-gen` was live; the brief held Astra to four threads, 8 GB and no GPU. Its verdict is to close M13, run both pilots, and charter a narrower v2 than the sketch implies. Most of its figures are marked recomputed in its report and were not run again here; the rows say which claims were checked.

| # | Astra's finding | Checked here |
|---|---|---|
| 1 | The closeout's "the signal shrank; the noise did not grow" is not supported: the probe's per-trajectory trunk variance is 0.0095 at iteration 25, 0.0136 at 50 and 0.0265 at 400 | **Confirmed** in `data/runs/m13-grad-probe-ctl/report.md`. The three reads differ in replay age and clipping, as Astra says. ADR-0139 is a record and is not edited; the sentence is routed as `O-076` |
| 1 | On the 3,839 fresh games, sharpening the priority distribution has a positive outcome derivative, +0.057 ± 0.021 per unit of logit multiplier | **Not recomputed.** Astra calls it exploratory. Routed with `O-076` as a positive control for the probe |
| 2 | "Search off does not lose" rests on a checkpoint chosen after the fact: iteration 177 scores 47.4% and iteration 173 scores 51.3% against the same control | **Agrees with the record** (ADR-0135's addenda and the arm's file say so). No new action |
| 3 | In the eight `onp405` stores 2.62% of sampled non-pass priority picks have an empty controller return, and 14.19% of picks with targets differ in target count between the sampled and the returned record. The loader builds the forced path from the return | **The mechanism is confirmed in the code; the two figures are not recomputed.** The priority factor is not touched by it. The target and X factors can be forced along a path the teacher did not sample. Routed as `O-077`, to be read before the pilot's target and surface diagnoses are trusted |
| 3 | `--check-mu` drops windows whose loader pick differs from the served one and does not say how many | **Confirmed in the code.** Its 0.0039-nat figure is conditional on the join. Goes with `O-077` |
| 4 | Clustered by matchup, the promoted average's plain read is 1.99 standard errors and lookahead's is 3.77 | **Not recomputed.** Routed as `O-078` |
| 5 | The sketch's one interface for three training sources (a target distribution and a weight) cannot carry a negative advantage, a two-option comparison and a full distribution alike; the trainer also divides by the trajectory's length | **Accepted as a charter question,** `O-079`. The division is at `anvil/training/rl.py`, not rechecked line by line |
| 6 | Forge's card-naming heuristic reads the opponent's library | **Confirmed** at `PlayerControllerAi.java:1800–1809` in the fork. `O-073`'s question is answered; its note says so |
| 7a | The scorer fed a pick back through a linear map of (context, pick), so two blockers swapping attackers left the same memory | **Confirmed and fixed:** the map is now two layers, with a swap test. The sizing figures are of the linear form |
| 7b | The free combat read-out scored a row's second factor on rows chosen by the stored labels | **Confirmed and fixed:** the free read-out keeps only each row's first factor (how many attack, which attacker is blocked) |
| 7c | Attack-number agreement uses one argmax and serving uses two stages | **Left,** as in Neon's D7.2 |
| 7d | The tuck fill counter, the close script's rounding and the budget rule's inclusive bound | **Not changed.** The bound is the difference between t ≥ 1 and t > 1 at two decimals |
| — | Sixty-five of 116 held-out deck pairs also appear in training | **By design:** the split holds out games, and the plan claims no more |
| — | Neon's statement that the offline loader lacks `tgt_allow` is wrong | **Not checked;** nothing rests on it |

**On the trial itself.** Codex ran headless with no approval path and needed none: the read-only sandbox let it stream stores and compute, which Neon's plan mode could not. It read the Neon reviews only after writing its findings, as asked. It was faster than Neon (12 minutes against 16) and ranged wider: it reconciled stores and recomputed paired reads where Neon read code closely. The two overlap little, which is the case for asking both.

---

**Verdict.** I would close M13, proceed with both pre-charter pilots, and charter a narrower v2 than the sketch currently implies. M13 established a plateau under the tested training recipes, considerable checkpoint instability, and a useful improvement from inference-time lookahead. It did not establish why learning stopped. The unified scorer is a sensible engineering direction, and the decision to separate it from the proposed critic is particularly good. My largest concern is that the project is about to undertake a substantial reconstruction of its decision boundary before establishing that it can reliably teach an improved policy through that boundary. There are also discrepancies between sampled decisions, stored answers and training examples that deserve attention before the scorer pilot is interpreted.

## Scope and evidence

I reviewed Anvil at `36eb5c9` and the Forge fork at `2d10c8b369`. I made no changes, launched no runs and used no GPU. I wrote my independent findings before opening the earlier Neon reviews.

Throughout, **Read** means evidence recorded in a file or established by inspecting code. **Recomputed** means I calculated the result independently from the stored data. **Inference** identifies my interpretation or recommendation. Uncertainties are one standard error, and differences in playing strength are percentage points (pp), unless otherwise specified.

I use these abbreviations for frequently cited documents.

- **Closeout** — [ADR-0139](docs/decisions/ADR-0139-m13-closeout.md)
- **Arms** — [ADR-0135](docs/decisions/ADR-0135-m13-build3-arms.md)
- **Record** — [M13 running record](docs/design/m13-running-record.md)
- **Sketch** — [v2 architecture sketch](docs/design/v2-value-architecture-sketch.md)
- **Pilot** — [scorer pilot](docs/design/v2-scorer-pilot.md)
- **Audit** — [full decision-surface audit](docs/ops/decision-surface-audit-full-2026-12.md)

# Ranked findings

## 1. The closeout overstates what is known about the learning signal

**This is a substantive error in the diagnosis.**

**Read.** Closeout lines 13–15 say the signal shrank and the noise did not grow. The project's own wide-eight gradient measurements give the following raw per-trajectory trunk variances.

| Checkpoint | Variance |
|---|---:|
| 025 | 0.009464 |
| 050 | 0.01358 |
| 400 | 0.02647 |

Source: `data/runs/m13-grad-probe-ctl/report.md:9,20,31` and Record lines 723–742.

The last estimate is 2.8 times the first. These are imperfect comparisons because of replay age, clipping and rejected trajectories. They certainly do not establish constant noise. Neither do approximately constant AdamW update magnitudes, since the optimizer rescales its inputs.

The better fresh-data experiment establishes something narrower. The estimated squared norm of the mean outcome policy gradient is only 0.35 standard errors from zero, and its cross-product with the λ = 0.9 estimate is 0.99 standard errors from zero. The experiment measured the policy-gradient component, with no optimizer step. See `data/runs/m13-onp-probe/read.txt:2–17`, Record line 1079 and `anvil/training/rl.py:2628–2642,2671–2675`.

**Recomputed.** I found an exploratory signal in those same games by asking a much lower-dimensional question. Would slightly sharpening the priority-choice distribution improve the sampled policy's outcome?

For a multiplier on the priority logits, evaluated at one, the derivative of the chosen action's log probability is its log probability plus the distribution's entropy. Both are already stored. I multiplied that score by outcome minus the pre-action critic estimate, summed priority windows within a seat, combined the two seats within each game, and calculated the uncertainty across games.

The result over 3,839 games was **+0.0570 ± 0.0213 reward units per unit of logit multiplier**. The two halves of the data gave +0.0347 and +0.0794. A constant 0.5 baseline gave +0.0650 ± 0.0298.

I used `.venv/bin/python -B -c` to stream the eight `data/trajectories/onp405-[0-7]-*/mu.jsonl` files and their `obs-*.zst` records, joining them to `data/runs/m13-onp-probe/values-onp.jsonl`. I matched all 7,678 seat trajectory lengths and excluded game 857, seat 1, following the probe. The score identity follows from `anvil/policy/model.py:935–944` and `anvil/policy/sampling.py:126–146,184–186`.

**Inference.** This is exploratory. I examined several factors, the probabilities are rounded, and sharpening alone leaves the greedy choice unchanged. It is evidence that the negative result of a high-dimensional test can coexist with a detectable direction in policy space. It is not evidence of a deployable 5.7pp improvement.

I would correct the closeout and use this as a cheap positive control. Prespecify a few interpretable directions, confirm them on independent games, and include directions that change candidate rankings. Split pass versus act, choice among actions, and replay versus fresh data. That would distinguish several explanations for the plateau much more efficiently than extending the existing omnibus probe.

## 2. The actual training treatment includes instability and checkpoint selection

**The evidence supports dropping expensive plateau search. The non-loss claim is too strong.**

**Recomputed.** I streamed the two seat assignments in `data/runs/h2h-{ns173,ns177pin}-ctlarm-s*/games.jsonl`, scored draws and caps as half, excluded voids and paired by game index across seats.

| Search-off checkpoint against control 064 | Games scored | Score |
|---|---:|---:|
| Scheduled endpoint 177 | 9,997 | 47.395% ± 0.397 |
| Subsequently selected 173 | 9,998 | 51.310% ± 0.391 |

The difference between those checkpoints on common seeds was **3.915 ± 0.477pp**, in four iterations. I also reproduced the second control's 063 versus 064 difference of +2.06 ± 0.64pp against plain.

**Read.** The promoted weights average iterations 169–173. The average was constructed after its endpoint had won the head-to-head. The second control changed several things together and also substituted its head-to-head checkpoint after examining its close. Arms lines 193–215 and 225–262 document these qualifications unusually well.

**Inference.** A procedure that occasionally drops several points has a real cost, especially if its successful deployment requires inspecting its trajectory and selecting a convenient earlier checkpoint. That instability belongs in the treatment's evaluation.

I would retain the existing checkpoint as an exploratory promotion, leave `iter-405` as the pilot reference, and evaluate future arms using a symmetric, prespecified checkpoint rule plus the raw endpoint and a stability measure. Report time spent recovering from excursions. Use independent training repetitions before attributing a small gain to a recipe.

## 3. The pilot's training context and the sampled policy are measurably different

**This is a data-contract problem with consequences for the pilot.**

**Recomputed.** While streaming the same eight on-policy stores, I joined sampled priority choices to their recorded controller returns by store, game and sequence.

- Of 223,042 sampled non-pass priority choices, **5,843 had an empty controller return**, or 2.62%.
- Among returned choices for which either record contained targets, **6,833 of 48,162 had different target counts**, or 14.19%. I included target lists on the returned sub-abilities.

These are discrepancies between representations. Some may be legitimate trimming, refusal, repair or different encodings of the same decision. I have not classified them as illegal plays.

**Read.** The server records sampled picks before realization. The supervised loader constructs conditional labels from the controller return. The reinforcement learner has a separate path that recovers sampled choices. See `anvil/bridge/server.py:811–832`, `anvil/policy/sampling.py:126–146`, `anvil/training/dataset.py:653–657,696–744` and `anvil/training/rl.py:139–164`.

The pilot's offline-teacher check explicitly discards examples whose loader choice differs from the served choice, at `anvil/training/scorer_distill.py:212–215`. Consequently the small reported log-probability gap is conditional on a successful join and choice match.

**Inference.** The priority-choice KL remains useful. The conditional target and X losses can be trained or evaluated on a different prefix from the sampled one. This particularly matters when diagnosing a failed surface.

Before interpreting the pilot, produce a reconciliation table for sampled, transmitted, accepted and finally applied decisions, by factor and reason for change. Preserve both attempted and applied answers. Count excluded records in every fidelity report. This should become a permanent invariant of v2.

## 4. The strongest surviving positive result is lookahead, followed by a transfer clue

**The project is giving too little weight to the distinction between these results.**

**Recomputed.** I independently paired games by seat and index, verified the common seed and unordered deck pair, and applied `anvil/evals/game_score.py:1–40`. The promotion paths are in `docs/data/arms/m13-nosearch.yaml:11–33`. The lookahead comparison used `data/runs/la405pinarm-s*/games.jsonl` against `promo-i405pinarm-s*`.

| Comparison against 405 | Paired games | Difference | Ordinary SE | Seed-cluster SE | Matchup-cluster SE |
|---|---:|---:|---:|---:|---:|
| Promoted average, plain | 4,998 | +1.441 | 0.708 | 0.712 | 0.724 |
| Promoted average, Monte Carlo | 4,983 | −0.331 | 0.716 | 0.725 | 0.695 |
| Promoted average, precons | 5,000 | +2.780 | 0.686 | 0.696 | 0.703 |
| 405 with lookahead, plain | 4,997 | +2.321 | 0.549 | 0.558 | 0.616 |

For the clustered estimates I retained the game-weighted mean and summed centered paired differences within each cluster, with the usual finite-cluster correction.

The plain promotion moves from 2.03 to 1.99 standard errors when grouped by the 195 unordered matchups. Lookahead remains at 3.77. The precon result is positive in both seat assignments, +2.86 and +2.70pp.

**Inference.** Matchup clustering is a sensitivity analysis. The appropriate uncertainty depends on whether the target is this exact schedule or a population of matchups. Neither estimate includes training-run variability.

The precon result deserves an explicit transfer hypothesis and a fresh replication. The Monte Carlo result makes a general-strength claim premature. Lookahead is the cleanest available demonstration that better decisions are available to this system at 405.

## 5. The proposed common training-source interface is underspecified

**This is a design defect I would resolve before chartering.**

**Read.** Sketch lines 149–157 propose that the outcome gradient, engine values and critic all yield a target distribution over options and a weight, allowing the trainer's loss to remain unchanged.

A negative sampled advantage, a comparison between two evaluated alternatives out of fifteen, and a distribution across all fifteen legal alternatives carry different information. An ordinary nonnegative weighted cross-entropy target cannot generally express all three without additional assumptions.

The current trainer also divides the policy loss by the realized trajectory length (`anvil/training/rl.py:1055–1060,2506`). That length is partly a consequence of the actions taken. It affects the objective and can prevent the usual action-independent baseline cancellation. Skipping forced windows changes this normalization again, along with the time scale of λ.

**Inference.** Keep the single-source decision. Give the trainer a common *decision record* containing legal support, evaluated support, complete answer or prefix, behavior probabilities, source provenance, uncertainty and weighting. Permit source-specific loss reductions. Require numerical gradient-equivalence tests for any claim that the reductions are interchangeable, including negative advantages and partial candidate sets.

Decide the unit of optimization before removing callbacks. I would use a complete agent decision, keeping an independent event clock for value estimation.

## 6. Forge's card-naming heuristic really does have privileged information

**This resolves an open factual question in the sketch.**

**Read.** In the fork, `../forge/forge-ai/src/main/java/forge/ai/PlayerControllerAi.java:1800–1809,1828–1829` accesses the opponent's library. Lines 1860–1893 also construct an opponent card pool and consult the registered deck's key-card list. `../forge/forge-game/src/main/java/forge/game/Game.java:893–906` establishes which zones enter that pool.

The default branch matters. Disruptor Flute and Curse of Silence have naming scripts without the special `AILogic` parameter (`../forge/forge-gui/res/cardsfolder/d/disruptor_flute.txt:6` and `c/curse_of_silence.txt:7`).

**Recomputed.** I observed 98 and 82 naming callbacks associated with those cards respectively in the eight on-policy stores.

**Inference.** Close the investigation portion of `O-073` as confirmed. Do not adopt this heuristic as an unquestioned public-information teacher. Build a legal-information naming baseline and test the whole training and serving path by varying hidden cards while holding the acting player's information fixed. The frequency with which privileged access actually changes the returned name remains unmeasured.

# Answers to the eight questions

## 1. What did M13 show?

**Read.** It delivered substantial engineering evidence. Forced replay reproduced 389 of 420 games exactly and another 26 at every served decision. The queue replacement reproduced 480 of 480 games. The closeout openly records the missing soft-target arm, the skipped truth-stream layer and the components left unablated (Closeout lines 26–35).

The approximately 84-hour arms tested continued learning from a plateau. Search cost about 1.20 hours per iteration versus 0.44 without it. The earlier climb of +9.46pp remains unattributed (Closeout lines 9–22).

**Inference.** The defensible conclusion is that these experiments give insufficient reason to pay the search premium for further plateau training. They provide little evidence about what produced the climb or about learning from an earlier checkpoint. The second control is a package comparison, and the search-off result depends on endpoint policy.

I would also withdraw any remaining causal attribution of the second control's final loss to batch ordering alone. The later correction in Arms line 215 matters because a changed seed also changed replay selection. A cheap discriminator is to freeze the exact replay identities and vary only their order, then hold order fixed and vary the identities.

## 2. Is the diagnosis behind v2 earned?

**Read.** The project has evidence for weak credit assignment, limited action discrimination, missing information in the representation and incomplete control of the game.

The pair-fork experiment found an estimated standard deviation of 0.114 in true outcome differences across 503 first-main decision pairs from 100 games. In the uncertain-choice stratum, the policy's preference was only +0.003 ± 0.004. These comparisons exclude pass, lands and mana abilities and condition on the actual hidden hand (Record lines 857–862).

The full-visibility critic improved contested-position ranking by approximately 0.105 ± 0.024. Its action-value experiment achieved correlation 0.117 ± 0.049 against rollout differences, versus the policy's 0.172 ± 0.040, on 466 points from 95 games. Neither establishes superiority of the new action-value method. The consistency experiment reduced the λ-dependent rise to 68% of its previous size while also changing cap treatment (Record lines 950–963, 1076–1086).

**Inference.** These findings support a credit-assignment hypothesis. They leave several credible competing explanations.

| Explanation | Cheapest discriminating read I would make |
|---|---|
| The outcome gradient is too noisy. | Replicate prespecified low-dimensional projections on fresh games and compare their signs with actual small updates. |
| Replay and optimizer dynamics erase useful updates. | Compare fresh-only and replay updates at matched realized KL, using frozen example identities. |
| Candidate representations alias strategically different actions. | Count indistinguishable candidate representations with different rollout values, especially abilities sharing a host. |
| The behavior policy rarely samples useful alternatives. | Stratify engine-estimated regret by policy probability, including pass and land choices. |
| The limitation is opponent or deck distribution. | Cross-tabulate paired improvement by matchup, opponent and play/draw, then replicate on fresh matchups. |
| The sampled training objective poorly predicts greedy strength. | Measure sampled and greedy changes separately after the same controlled update. |

The zero ability projection is especially concrete. Audit lines 164–174 document zero weights and zero gradient rows through the lineage. That deserves an intervention before making stronger claims about insufficient network capacity.

## 3. Is the v2 design coherent? What about the ten decisions?

**Inference.** The latest decisions are considerably stronger than the original three-regressor proposal at Sketch lines 7–27. I favor policy logits, supervised imitation, one improvement source at a time, engine adjudication, and a diagnostic role for privileged value estimation.

I would make the following decisions against the current list at Sketch lines 163–176. Traffic figures below are **read** from Audit lines 11–16, 109–123 and 194–203.

| Decision | My judgment |
|---|---|
| **1. Empty handover list, including payment and naming** | Keep complete coverage as the destination. Stage the transfer of control. About 49 payments per seat-game justify building the representation and logging immediately. Require measured feasibility, refusal rates and playing strength before replacing the auto-payer. Naming needs the information-boundary fix above. |
| **2. Optional-cost variants in the mask** | Agree. The reported 13.9 asks per seat-game include mask-building traffic. Count distinct legal variants and completed choices separately before estimating learning value or compute cost. |
| **3. Count one-option asks as non-decisions** | Agree, provided the legality check includes any genuine decline or alternative. Preserve the event and the reason it was forced. |
| **4. Filtered event history by turn** | Agree in principle. The current eight-record history is full at 99.7% of windows and heavily populated by bookkeeping. Measure event lengths and inference cost first. Store revealed-card identity and its visibility lifetime explicitly. A learned hidden-card prediction should not be responsible for remembering a known fact. |
| **5. Skip pass-only priority asks** | Agree. They account for roughly 29% of pool and 44% of precon priority traffic. Separately specify stop behavior, value timestamps, return discounting and loss normalization. |
| **6. Remove the mode gate and aim the chosen modes' targets** | Agree. The gate replaced 18.2% of bridged mode answers. Treat mode selection and legal target completion as one constrained decision, with a replay test for the completed spell. |
| **7. Read ability text at the pointer** | Strongly agree. Add automatic checks for table coverage, nonzero gradients, train/serve parity and sensitivity to changing the ability while preserving its host. Measure the incremental benefit separately. |
| **8. Offer decline when legal** | Agree. The reported 72.5% optional library picks make this meaningful. Distinguish a deliberate decline from refusal, no feasible choice and server fallback. |
| **9. Add the missing boundary records** | Strongly agree. Add attempted and applied answers, stable candidate identities, visibility, probe status, repair reason and the complete legality mask. Make the store sufficient for an independent replay audit. |
| **10. Remove fixed caps** | Agree on semantic completeness. I would use variable-length and structured decoding with explicit resource limits and counted failure modes. Enumerating arbitrarily large numerical ranges is an unnecessary implementation commitment. Most measured cuts are rare, and some observations are censored by the existing fork. |

The hardest issue is payability. The sketch promises masks that never omit legal options while acknowledging that some feasibility checks will require refusal and rollback. Those properties need separate testable definitions. Measure false exclusions, admitted-but-infeasible options, rollback fidelity and side effects independently.

I would keep the agreed upstream merge after the pilots and require a fresh era bridge before comparing v2 strength to historical results.

## 4. Do the pilots answer their questions?

### The scorer pilot

**Read.** The amended pilot is a sensible practical test of whether a newly initialized network can reproduce the current policy on the existing boundary within a fixed budget. It includes a new output normalization, sequential combat, value imitation and removal of plan and schedule carry. It retains the old ability inputs and mode gate (Pilot lines 9–23, 37–67).

The sizing fit's 94.9% priority agreement becomes 72.7% where the teacher acts. Block agreement was 69.4% on 513 choices, and X agreement was 50% on just 54. The 499-game smoke result was −3.61 ± 2.26pp. These are useful diagnostics, with little power to settle the architecture.

**Recomputed.** I checked the first eight older stores and sixteen new self-play stores by streaming their game records. Across 11,520 games I found no repeated game seed or overlap with the evaluation seeds. However, 65 of 116 unordered validation deck-pair identities also appeared in training, including 35 in the same order. The split at `scorer_distill.py:116–139` holds out scheduled occurrences. It supports a held-out-game claim. It does not establish unseen-matchup generalization.

**Inference.** Keep the agreed −1pp point-estimate rule as a practical triage decision. Its interpretation needs sharpening. At the planned 0.7pp SE, an observed difference of zero has a one-sided 95% lower bound around −1.15pp. Under a normal approximation, even a genuinely −1.5pp student passes the point rule about 24% of the time.

I would report a separate statistical conclusion, allowing an inconclusive result whenever the uncertainty spans the margin. Require fresh confirmation before relying on equivalence for a costly charter commitment.

Three failure interpretations need particular care.

- **Carry.** If the student fails against served 405 and passes against carry-disabled 405, that establishes a different comparison. Retain both verdicts.
- **Surface form.** Agreement below 90% on 300 elements with less than 10% KL improvement is a useful flag. It cannot establish that a joint head fixes the playing-strength gap. Examine teacher margins, whole-answer agreement and a paired replacement of the suspect surface.
- **Drift and budget.** The amended student self-play test is sensible. Match the comparison by opponent, deck and task mix and also inspect greedy deployment. A one-SE learning-curve improvement is weak evidence for doubling. Specify what happens after the doubled budget.

A result would be uninterpretable as evidence against the scorer architecture if the two policies were evaluated with materially different realized actions, different supported candidate sets, unaccounted fallbacks, or substantial unresolved teacher reconstruction errors. A failure of this training package would still be useful.

### The lookahead-distillation pilot

**Inference.** This is the right second experiment, and the more important one.

First, separate two questions currently being conflated. The deferred soft-target arm focused on **unacted**, below-threshold alternatives (Arms lines 65–71). The deployed lookahead improvement includes decisions that actually override the natural action, sometimes committing a surface answer too (`docs/design/anvil-design-v2.md:163–175`). Distilling the second does not settle the first.

I would use the following design.

1. Verify 405's lookahead lift on the pilot pin and evaluation distribution. Freeze its search allocation, acting rule and complete action bundles.
2. Generate training labels on disjoint seeds, recording evaluated support, intervention frequency, margins and independently checked label reliability.
3. Branch from identical 405 weights. Compare search-target training with a compute-, data- and anchor-matched imitation control, and also retain unchanged 405.
4. Measure **network-alone** strength on fresh paired games. Prespecify the endpoint, cost budget, opponent and transfer checks.

My proposed practical success threshold is **at least +1pp against unchanged 405**, with a positive lower confidence bound against the matched control and credible evidence that the teacher still provides a lift. A failure would require an upper confidence bound below the minimum worthwhile gain after adequate training and verified label fidelity. Everything between those outcomes is inconclusive.

Report the fraction of the contemporaneous teacher lift recovered, with uncertainty, and the generation cost per recovered point. If the teacher's own lift disappears or the matched control improves equally, the experiment cannot establish successful transfer of search information.

## 5. Where is the measurement method fooling itself?

**Read.** The project does several things well. It preserves paired schedules, records failed experiments, corrects decisions publicly in the running record and distinguishes engineering checks from playing-strength reads.

**Recomputed.** The second control's in-loop lookahead comparison looks less precise after respecting its repeated schedule. I joined the checkpoints using `data/training/m13-control2/iter-*/arms-report.json` and inspected `scripts/inloop_reads.py:31–38,96–126`.

The nominal 400 paired observations per read correspond to 200 seeds and 40 unordered matchups. Averaging across the thirteen checkpoints gave −0.050pp, with SE 0.698 by seat/index, 0.751 by seed and 1.069 by matchup. Restricting 405's separate lookahead read to those same 40 matchup identities gave +2.68 ± 1.07pp across 1,270 games. Those were different seeds and configurations.

**Inference.** That makes the apparent disappearance of lookahead interesting. It does not isolate a checkpoint interaction. Compare the same seeds, allocation and search settings, then swap actor and leaf separately.

Other improvements I would make are straightforward.

- Separate evaluation-game variability, deck-distribution variability and training-run variability in reports. A large head-to-head battery only reduces the first two.
- Freeze the selected endpoint, comparison population, cap utility and extension rule in a machine-readable record before training. The search-off YAML correctly discloses that it was written retrospectively.
- Apply decisions to unrounded statistics, preserve paired counts, and report exclusions and both seat assignments.
- Reserve a genuinely fresh confirmation schedule. Reusing the same 11-07 games is efficient for development and increasingly weak as independent confirmation.
- Spend fewer games sharpening the estimate of one selected checkpoint against one selected control. Spend more on short replicated training branches and discriminating interventions.

## 6. What is missing, and what is failing to earn its keep?

**Inference.** I would expect five capabilities before a large v2 investment.

1. **An end-to-end action fidelity report** covering sampling through application and subsequent training reconstruction.
2. **A small fixed decision benchmark** with engine-adjudicated alternatives, including pass, mana, land, ambiguous abilities, compound combat and hidden-information cases.
3. **An information-boundary test suite** that changes inaccessible information and checks that public observations, masks and served predictions remain invariant.
4. **A single explicit outcome contract.** The differing treatment of caps and draws is already acknowledged at Sketch line 26. Compare `anvil/training/rl.py:595–598,765–772`, `anvil/training/dataset.py:532–551` and `anvil/evals/game_score.py:1–40`. Preserve the underlying terminal reason even when a particular experiment chooses a different utility.
5. **A costed v2 ladder** with throughput, memory, teacher-generation cost, decision coverage and strength requirements for each rung. Include a minimum viable boundary that can be evaluated before completing every tail callback.

I would retire unused machinery from the new architecture. The scorer pilot itself carries about 2.2 million unused plan and schedule parameters (Pilot line 15). I would also defer the next-event head, broad critic reconstruction and elaborate reporting views that cannot enforce their own decision rules. The underlying chronological evidence is valuable. Maintaining multiple summaries of a shifting experimental verdict is less valuable.

## 7. Specific code findings

These are the changes I would prioritize in addition to the sampled-versus-applied discrepancy in finding 3.

| Severity | Evidence and consequence | Change |
|---|---|---|
| **High for v2 expressiveness** | `anvil/policy/scorer.py:148,213–216,485–517` uses a sum of affine projections of concatenated context and pick vectors. Swapping the attackers assigned to two single blockers leaves the same accumulated vector at the next row. The context sum and pick sum are unchanged. Earlier ordered picks can collapse similarly. | Use a nonlinear interaction between context and pick, positional assignments, or an explicit residual assignment state. Add a swap counterexample test. |
| **High for pilot diagnosis** | `scorer.py:549–557` returns free combat logits without the executed picks. `anvil/training/scorer_loss.py:95–106,136–140` still determines defender and block-count inclusion from stored labels. A student that declines an attack can be credited on a defender decision it would never execute. | Return executed picks and active-factor masks. Report full declaration agreement, conditional agreement and coverage separately. |
| **Medium** | Attack-number agreement uses a joint categorical argmax, while `scorer.py:463–482` serves the two-stage attack-then-count decision. Probabilities `(0.40, 0.35, 0.25)` give different greedy answers. | Keep the distributional loss if desired. Measure agreement using the actual serving decoder. |
| **Medium** | `anvil/training/scorer_distill.py:190–223` ignores the supplied seat in its check, filters choice mismatches and calculates uncertainty across windows. | Respect the seat, disclose rejected joins, compare greedy predictions directly where available, and cluster uncertainty by game. |
| **Medium** | `anvil/bridge/server.py:869–887` increments `tuck_filled` according to final index membership in the hand-ID map. A fallback card with a perfectly valid ID can therefore be added without incrementing the counter. | Record the number of decoder-resolved picks before filling and count the actual additions. |
| **Medium** | `scripts/arm_close_report.py:67–91,109–118` rounds before applying rules, checks a limited set of metadata and has no zero-SE handling in the paired ratio. `docs/data/arms/v2-scorer-pilot.yaml:63–68` uses an inclusive one-SE threshold where the prose says more than one. | Decide on full-precision values, validate each paired game's identity and seat, handle identical arms, and test boundary cases. |

The affine-memory issue is a mathematical consequence of the implementation. It may have little effect on imitation of today's independently decoded teacher. It is a poor foundation for the richer coordination v2 is supposed to learn.

I would additionally audit grouped combat legality before treating the scorer as a general legality-preserving decoder. `anvil/training/dataset.py:302–318` and `anvil/bridge/server.py:1045–1063` deserve tests involving legal assignments that differ within a group. I did not prove a frequency of invalid combat answers.

## 8. If it were mine

I would do these three things in order.

1. **Establish the decision and evaluation contracts.** Reconcile the existing stores, fix the pilot diagnostics, settle naming privilege and outcome semantics, and freeze checkpoint and uncertainty rules. This can begin with the data already on disk.
2. **Complete the scorer pilot under its recorded budget.** Keep the original pass rule visible, classify materially ambiguous outcomes honestly, and use targeted counterexamples or surface replacements to diagnose failures. Avoid committing to a full Forge rewrite based on this experiment alone.
3. **Run the controlled lookahead-distillation pilot.** Make network-alone improvement against a matched training control the central charter decision. Use its result to choose the first improvement source, then merge and bridge the fork and build v2 in independently measurable stages.

I would stop extending the current gradient-norm probe, stop treating arbitrary checkpoint endpoints as representative without a prespecified aggregation rule, stop paying for routine plateau search without an explicit learning hypothesis, and stop adding scope to v2 merely because an incomplete callback has been found.

# What I could not check

I did not execute model inference, training, tests, a game or a replay. I therefore could not verify the completed scorer fit, actual-serving parity of its latest checkpoint, the planned carry-disabled comparison, or the causal effect of any proposed fix.

My trajectory reconciliation covers the eight older on-policy stores. The split check also covers the sixteen new self-play stores available for inspection. It does not certify the entire live generation or final heuristic-seat ingestion.

I did not independently reproduce the GPU gradient tensors, critic training, or engine rollout labels. Those numerical results are identified above as read from the project. The scalar policy projection is my independent calculation using stored outputs. I have not replicated it on untouched data.

Finally, I cannot determine the true variance across training runs from the existing arms. That limitation is material to the interpretation of every small recipe difference.

# Comparison with the earlier reviews

I opened the earlier reviews after writing my independent findings.

I agree with [Neon's December 7 review](docs/ops/neon-review-2026-12-07.md#L39-L54) about checkpoint selection, with its [December 8 audit](docs/ops/neon-audit-2026-12-08.md#L46) about the evidence for rising gradient variance, and with the [gates review](docs/ops/neon-gates-review-2026-12-10.md#L36-L47) about keeping critic-Q out of the architecture's critical path. I also agree with the [scorer review's](docs/ops/neon-scorer-review-2026-12-11.md#L93) distinction between joint attack argmax and the serving decoder.

I am more conservative about treating the selected search-off result as evidence of non-loss, and I prefer the owner's eventual single-source improvement experiment to combining several improvement losses immediately.

One specific disagreement concerns the scorer review's assertion that offline `PriorityWindows` lacks `tgt_allow` (lines 71 and 219). The current `dataset.py:812–822,961–977` constructs and collates that mask when the record supports it. Actual mask coverage remains an empirical question.

The additional findings I would carry forward are the detectable scalar policy direction, the sampled-versus-returned decision discrepancies, the affine scorer's loss of assignment identity, the matchup-level uncertainty checks, and the confirmed privileged card-naming path. Collectively, they strengthen the case for a carefully instrumented v2 boundary and weaken the case for declaring the current policy exhausted.