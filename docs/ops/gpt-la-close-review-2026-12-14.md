# Astra's review of the lookahead pilot's result and close (2026-12-14)

Brief: `data/runs/gpt-2026-12-14-la-close/brief.md`.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Every headline figure and both selections reproduce | Neon recomputed the same figures apart from Astra; the two tables agree with the packet to the printed digit | Holds (two independent recomputations) |
| Two more games crashed than the record says (generation plain game 164, precon reference game 590) | The session read the arms' `games.jsonl`: `lagenparm-s1` game 164 is a `StackOverflowError` and `lardpc405-16arm-s0` game 590 a `NullPointerException` | Holds; the record is corrected by an appended entry |
| The registry's Phase 0 figures set a selected dose against a placebo selected at another step | The session read `compare-T0.05.log`: the dose is step 1,000 (+0.00173), the placebo's selected step is 500 (+0.00035) and its step 1,000 reads -0.00061 | Holds; the registry note is corrected |
| The direct paired comparison of the doses is +0.14 +/- 0.34pp | Not recomputed by the session; Neon reports the same figure | Taken from the two reviews |
| `Now` is headed 12-11 and covers events to 12-14 | Read | Holds; the header is changed |
| The pass supports the engine first in `O-011`'s test, and not the engine as v2's chosen source | A reading, and Neon's too | Put to the user; `O-010` returns to waiting-user until they answer |

---

**Verdict.** [C] The pilot passes its agreed rule. I reproduced the figures, both checkpoint selections and the strict close. [I] There is good evidence that these particular networks improved against the heuristic, considerably weaker evidence that the recipe reliably produces a point of improvement, and insufficient evidence that lookahead's information specifically caused the improvement. I would close `O-010` as passed and start `O-011` with the engine. I would leave the choice of v2's training source open. The distinction matters because this experiment used an established network, a particular opponent and one training seed.

[R] Read from evidence or code. [C] Independently recomputed. [I] Interpretation or recommendation.

## 1. Numerical audit

[C] I streamed the worker records, checked them against the merged records, validated seeds, ordered decks, schedules and jar identity, and paired by base, seat and index. All headline figures reproduce.

**[C] Differences in percentage points, with one standard error.** The final column rescored caps at half.

| Comparison | Base | Pairs | Gain | Game SE | Matchup SE | Up/down | Caps at half |
|---|---|---:|---:|---:|---:|---:|---:|
| Search − plain | 20270501 | 4,998 | +1.72 | 0.53 | 0.53 | 401/315 | +1.82 |
| T 0.05 − 405 | 20270511 | 4,999 | +0.18 | 0.53 | 0.59 | 353/344 | +0.07 |
| | 20270512 | 4,998 | +2.08 | 0.54 | 0.58 | 412/308 | +2.05 |
| | **Pooled** | **9,997** | **+1.13** | **0.38** | **0.40** | **765/652** | **+1.06** |
| T 0.025 − 405 | 20270511 | 4,999 | +0.58 | 0.57 | 0.64 | 416/387 | +0.56 |
| | 20270512 | 4,999 | +1.38 | 0.58 | 0.60 | 459/390 | +1.31 |
| | **Pooled** | **9,998** | **+0.98** | **0.41** | **0.42** | **875/777** | **+0.94** |
| T 0.05 − T 0.025 | Pooled | 9,997 | +0.14 | 0.34 | 0.34 | 580/566 | +0.12 |
| T 0.05 − 405, precons | 20270516 | 1,999 | +0.30 | 0.76 | 0.77 | 118/112 | +0.28 |

[C] Head to head, base 20270513, gave 4,997 wins, 4,914 losses and 87 caps. Averaging the two seatings within each of 4,999 seed indices gives **0.504151 ± 0.003083**, t = 1.35. Matchup SE is 0.002896. Both seats were routed [R].

**Missing games and caps**

| Read | [C] Losses from the intended sample | [C] Caps in scored pairs, treatment/reference |
|---|---|---:|
| Lift | Plain skipped 506 and crashed 164 | 39/29 |
| T 0.05 | Both arms skipped 633 and 218. Dose crashed 1413 | 60/74 |
| T 0.025 | Same two shared skips | 65/74 |
| Head to head | Both seatings skipped 2218 | 87 total |
| Precons | Reference crashed 590 | 12/13 |

[R] Against the heuristic, wins score one, rules draws half, losses and caps zero. Missing or crashed games remove both sides of the pair. Head-to-head caps score half. [C] No yield voids occurred.

[C] Even giving every missing T 0.05 pair the worst possible difference leaves +1.10pp. T 0.025 could just reach +1.00pp if both missing pairs favoured it maximally. Removing cap-containing pairs altogether gives +1.03pp and +0.97pp respectively. [I] Cap treatment matters at this margin, although neither alternative overturns the actual pass.

## 2. Execution against the plan

| Stage | Finding |
|---|---|
| Generation | [C] The random draw rebuilds exactly. All 500 matchups exclude the evaluation schedule. Same jar, mirrored seats, prescribed search flags and plain twin. Weighted recall recomputes to 0.90804 ± 0.00980 from 7,702 head and 78 floor positives. Lift t = 3.217 justified proceeding immediately. |
| Fit | [C] Six completed 4,000-step fits, 256,000 tilted draws each, no nonfinite steps. All six step-zero models equal the teacher. At step 2,000 each changed 208 tensors, none in the declared frozen groups. [R] Fresh AdamW, zero decay, 150-step warm-up, prescribed rates and 64/64/128 batch. |
| Selection | [C] Recomputed G and clustered errors from matchup sums, reapplied the limits to all 49 distinct evaluations and checked the selected file digests. Both selections follow the implemented rule. |
| Shakedown | [C] Recounted census and outcomes. T 0.05 had one cap, 2.147% veto, +0.055pp pass movement. T 0.025 had two caps, 1.704%, +0.011pp. No crashes or skips. Both clear. |
| Reads and close | [R/C] Reference, both doses, decision, head to head, then precons. No doubling. The decision checker passes and the strict dry-run packet matches byte for byte. Eight records and four justified omissions. |

**[C] Checkpoint rule, in raw leaf-value units**

| T | Eligible | Best eligible G | One-SE cutoff | Selected G at 2,000, 1e-5 |
|---|---:|---:|---:|---:|
| 0.05 | 17/25 | .003667 at 3,500 | .003309 | .003398 ± .000348 |
| 0.025 | 12/25 | .005108 at 4,000 | .004593 | .004768 ± .000478 |

[C] Every trained 3e-5 checkpoint failed X. Both unrestricted maxima were at 3e-5. The selector takes the best **eligible** checkpoint's error, an important clarification of the plan's wording. T 0.025's adjacent steps both fail void mass.

**Departures and timing**

- [R] The option-identity fix grew from an estimated 90–130 lines to 805 insertions. It passed the recorded smoke and equivalence checks. Identity rows use the first executable option of a grouped candidate and retain some old-matcher disagreements. These are defensible refinements of the literal target and join rules. The loader reads workers directly without the planned explicit ingest.
- [C] The 50 development matchups for G were properly withheld. The anchor evaluator additionally withheld 771 games by game, with 703 anchor matchups shared between training and development. This departs from an exclusively matchup-based split. The anchor training population also contains 433 eligible games on 131 evaluation matchups. [I] Evaluation seeds are fresh, but the schedule is only excluded from searched generation.
- [R/C] Verification initially stopped on one scan mismatch in 109,924 search rows. The tolerance was changed **after seeing it** to 0.1%. I confirmed game 595 played naturally. The join excludes the row. [I] Acceptable for this pilot, although the new tolerance lacks empirical justification. Keep `O-087` open.
- [R] Phase 0's disposable fit length and rate were session choices. Limits were finalized after Phase 0. Later-stage code and reviews finished during generation, contrary to the build timetable. The three interpretations were recorded at 07:47 during fitting, before strength games. None changed this outcome.
- [R/C] The closing session filled identities and resolved `lift-confirmed`, `T05-pass`, `T025-unclear` and `precon-reported`. I found no retrospective change to numerical decision thresholds. The post-read line 3 edit records prior agreement. Manual filling is a reproducibility inconvenience, with effective independent checks here.

## 3. How much the pass bears

[C] Approximate 95% intervals using matchup errors are **+0.34 to +1.92pp** and **+0.16 to +1.80pp**. Even a conservative two-dose simultaneous normal approximation gives approximately +0.23 to +2.03 and +0.04 to +1.92pp. [I] Positive improvement is credible under these sampling assumptions. A true gain exceeding one point remains unresolved.

[C] T 0.05's base difference is 1.90 ± 0.75pp by game, approximately 0.85pp SE allowing for matchup clustering. T 0.025's difference is 0.80 ± 0.81pp. The doses' paired differences correlate 0.63. Their direct comparison reverses from −0.40 to +0.68pp between bases.

[I] The split warrants replication. It does not justify discarding either base. The two doses provide correlated corroboration, with no demonstrated winner. Choosing the higher reading also makes its magnitude somewhat optimistic.

[C] Head-to-head's approximate 95% score interval is 49.81–51.02%. Precons span approximately −1.20 to +1.80pp. [I] Both are compatible with modest benefit and neither establishes broader strength.

[R] M13's adjacent checkpoints differed by 2.06 ± 0.64pp. [I] That is a warning about recipe inference, not a variance estimate to add mechanically here. Neither pilot SE includes retraining, generation or checkpoint-selection variability.

## 4. What caused the gain?

The disk already provides stronger evidence than the close discusses.

| Explanation | Evidence and remaining uncertainty |
|---|---|
| Meaningful search preferences learned | [R] Phase 0's fixed-step dose-minus-shuffled G differences at the chosen dose steps were +.00234 ± .00024 and +.00265 ± .00039. [C] Production G is positive on 49/50 development matchups for each dose. [I] Strong evidence of learning the leaf ranking. Its relationship to winning remains unisolated. |
| Generic fine-tuning, sharpening or shared-trunk drift | [R] Tilt-off identity and zero decay substantially weaken ordinary optimizer drift as an explanation. [C] T 0.05 nevertheless changes 3,718 anchored priority picks versus 732 tilted picks in development. Agreement on anchored teacher plays is 94.87%, falling to 91.49% for T 0.025. An active control remains necessary. |
| Improvement elsewhere in the network | [C] I streamed paired observations through the first differing record in every score-changing pair. Main-phase priority option changes account for 682 up/563 down at T 0.05, a net +119 of the overall +113. At T 0.025 they account for 776/693, net +83 of +98. [I] This supports the intended mechanism, without identifying causal windows or separating learned preferences from generic priority drift. |
| Schedule familiarity or opponent exploitation | [C] T 0.05 reads +1.10 ± 0.45pp on anchor-overlapping matchups and +1.20 ± 0.67pp elsewhere. [I] Pure schedule memorization looks less persuasive. Heuristic-specific exploitation remains plausible. |
| Favorable checkpoint, generation, or proxy selection | [C] G prefers the sharper dose and the disqualified high rate. [I] G is useful for measuring imitation, with no established calibration to game strength. Independent fits and outcomes are needed. |

[I] The lift and student gain use different matchups and treatments. No fraction of search's lift can be claimed transferred.

## 5. Consequence and next steps

[I] **Engine first in the source test, yes. Engine selected for v2 training, premature.** This teacher supplies engine transitions scored by its own learned value head. Neither the fresh scorer nor the outcome and critic alternatives received this comparison.

| Order | [I] Recommendation | Approximate box hours | Decision |
|---|---|---:|---|
| 1 | Close this pilot unchanged. Write `O-011` with common starting weights, budget, opponent, repeated fits, and decision criteria. | 0 | Doing nothing further with `O-010` is reasonable. |
| 2 | If attribution matters before v2, fit a shuffled-value control on this generation at the fixed T 0.05 recipe. Predefine how to handle drift and compare directly on 10,000 existing seeds. | 2.5–3 | Does correct option-value assignment beat an active perturbation? Reuse existing reference and dose games. |
| 3 | Repeat the T 0.05 selection with two fresh training seeds, sharing generation and existing reference games. | 6–7 | Does the recipe survive retraining? |
| 4 | Independently repeat generation, selection and a fresh 10,000-pair read of one predetermined dose. | 9–10 | Does improvement survive new training data and evaluation seeds? |
| 5 | Test the engine source on the unified scorer against a matched baseline, then alternatives under `O-011`. | Roughly 5–10 per initial comparison, excluding engineering | Does the finding generalize to the intended architecture? |

[I] My first additional **box expenditure** would be step 2. With a tight budget, proceed directly from step 1 to the scorer comparison. More games of the existing winner alone would resolve less.

## 6. Corrections to the written record

| [R] Original wording | Correction |
|---|---|
| Running record, 12-14 close: “One game crashed in the reads” | [C] Two crashed, including precon reference game 590, a `NullPointerException` in `getDividedValue`. Generation separately had plain game 164 crash. |
| Plan result: “They differ by 0.15pp against errors of about 0.4pp each.” | [C] The separately estimated gains differ by 0.15pp. The direct matched comparison is +0.14 ± 0.34pp. |
| Running record: “The precon read is level (line 6).” | [I] No difference detected at this size. Equivalence was not established. |
| Registry `O-010`: “It picks whether the engine is v2's first source” | [I] It determines which source `O-011` tests first. |
| Registry `O-010`: “T 0.05 G +0.00173 +/- 0.00021 against the placebo's +0.00035; T 0.025 +0.00257 +/- 0.00025 against -0.00008” | [R] This mixes selected and fixed-step placebo comparisons. Matched-step placebo G values are −.00061 and −.00008. Individually selected placebo values are +.00035 and zero. |
| `CLAUDE.md`: “The lift it distils read +1.72 ± 0.53pp.” | [I] Say the search used to generate its targets measured that lift. The amount causally distilled remains unknown. |
| `CLAUDE.md`: “Now (as of 2026-12-11)” | [R] The block covers events through 12-14. |

[I] The plan's result section otherwise expresses the narrow pass reasonably. I would retain its numerical verdict and explicitly attach the one-fit, one-opponent and attribution caveats to the engine-first recommendation.
