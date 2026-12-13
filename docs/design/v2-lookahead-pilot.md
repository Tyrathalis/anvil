# The v2 lookahead-distillation pilot: does lookahead's lift on `iter-405` train into the network alone?

**Doc status:** living · the third of [ADR-0139](../decisions/ADR-0139-m13-closeout.md)'s three pre-charter pieces (registry `O-010`); **a second draft of 2026-12-13, revised after two reviews of the first ([GPT](../ops/gpt-lookahead-plan-review-2026-12-13.md), [Neon](../ops/neon-lookahead-plan-review-2026-12-13.md)). The user agreed 12-13 to its proposals and to each open choice as the draft recommends. Two reviews of this draft the same afternoon ([GPT](../ops/gpt-lookahead-plan2-review-2026-12-13.md), [Neon](../ops/neon-lookahead-plan2-review-2026-12-13.md)) found that the dose rule picks the harshest dose, that the switched-off trainer is not an identity as coded, and that the batch's mix and the folds are not specified; those parts are to be talked over with the user and redrafted. Nothing is built or launched.** Three figures under "What is known" were corrected 12-13 from the second reviews.

The pilot asks one question: when `iter-405` is trained toward what lookahead prefers among a window's options, does the network alone get stronger than `iter-405`? The answer picks whether the engine is the first of v2's three training sources ([sketch](v2-value-architecture-sketch.md), "one training signal at a time"). It also carries the question of M13's deferred soft-target arm (ADR-0139, decision 4).

## What is known

- **Lookahead lifts `iter-405` by +2.32 ± 0.55pp** against the plain heuristic (4,997 pairs on the 11-07 seeds, jar `24598437de`, carry on; [record](m13-running-record.md), 12-05 and 12-06; both reviewers recomputed it). The pin's changes since that jar are confined to `-forcebranch`, which lookahead does not use.
- **What lookahead is.** It runs in the fork. At the bridged seat's quiet main-phase windows an allocation head decides whether to search (`-searchalloc 0.01855 -searchfloor 0.1`). A searched window plays every non-mana option, pass included, on its own determinised copy for 2 paired rolls; the network plays each copy to the seat's next quiet window and the value head scores it. When the best option beats the natural pick by 0.10 of win probability, the option is sampled from a softmax at temperature 0.025.
- **The 12-05 read also searched follow-up answers** (`-searchsurf 2 -searchsurfcap 8 -searchactkinds entity_one,entity_set,mode`). That second stage ran on 43% of searched windows and took 40% of the search's worker time. It selected 475 answer overrides and moved 249 priority decisions across the bar, 170 up and 79 down (Neon and GPT, recomputed twice). The first draft left it out.
- **Counts at size** (both reviewers; this session recounted the rows): 110,214 searched windows in 5,000 games, 22.0 a game. The rule fired on 7,886 (7.2%). 98,310 have two or more valued options.
- **A search identifies an option by its display string, cut to 60 characters, and forces the first match.** Options that print alike are not told apart: 39% of usable windows hold a repeated label and 27% hold one shared by distinct candidates of the network (Neon; 26% after the encoder's grouping, GPT), mostly `Play land`, and 310 of 6,161 applied non-pass choices (5.0%) played a different card from the one indexed (GPT, recomputed; this session read one example, four lands with one value). Dropping every repeated label leaves 91,256 usable windows, and leaves 15% of the teacher's probability on those windows outside the tilt, most of it lands in a hand that holds two or more (Neon).
- **The values are consistent between rolls.** Across 390,360 option pairs the two rolls agree in sign 90.6% of the time, with a two-roll reliability of 0.90 (Neon). An earlier check against four-roll end outcomes read a slope of +0.351 ± 0.073 below the acting bar and −0.061 ± 0.110 at or above it ([measurements](m13-prescoping-measurements.md)).
- **A search copy's forced option is played by the network, not the heuristic.** The first draft carried ADR-0111's caution; [ADR-0114](../decisions/ADR-0114-m12-route-b-rescoped-void-rescue.md) had already retired it.
- **Cost.** 5,000 games took 4.85 hours with lookahead and the carry, 1.03 hours plain with the carry, and 0.90 hours plain without it. A searched run without the second stage is not timed; Neon estimates 3.3 to 3.5 hours.
- **Earlier distillation toward the search lost strength or showed nothing** ([ADR-0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md)): 7 to 9pp lost at full strength, and −0.7 ± 1.9pp at a gentler setting that changed three things at once.
- **The scorer pilot's lesson.** A fresh network distilled from `iter-405` reads about 0.7 to 1.2pp under it, so this pilot starts from `iter-405`'s own weights.
- **The two servings of `iter-405` are different functions** (`O-081`). The offline no-carry teacher's top option differs from the 12-05 read's natural pick on 6.3% of searched windows (Neon, all 5,000 games; GPT reads 6.1% on 108). The first draft's 15% matched the pick to the first option with its label and so counted the label fault. The value and allocation asks never used the carry.

## The proposal

### One network, one target, no separate control fit

- **The network is `iter-405`'s, from its own weights, served without the carry everywhere.**
- **The treatment trains toward a tilted target on searched windows.** Let S be the window's options that are valued on both rolls and whose label is unique. The target keeps the teacher's total probability on S and redistributes it in proportion to the teacher's probability times exp(value / T). Every option outside S keeps the teacher's probability. The trained distribution is a mix of the teacher's and this target at a weight α. A window with fewer than two options in S is anchored.
- **Everything else is anchored to the frozen teacher,** combat included.
- **There is no control fit.** A network that starts at the teacher's weights and is trained toward the teacher has zero loss and zero gradient, so the first draft's control measured only weight decay (both reviewers). With weight decay at zero the switched-off trainer returns `iter-405` unchanged; that is checked as an identity of parameters before any fit, and the comparison that answers the question is **treatment against unchanged `iter-405`.**
- **A placebo stands in for the control, offline:** the same tilt with the values shuffled among a window's options. It is fitted and read in play only if the treatment gains and the cause is in doubt.

### Phase 0: an offline check on games already on disk

The 12-05 read's games are on seeds no read of this pilot uses. They are used for choosing the dose and for a fit that is thrown away.

1. **The label audit:** rows joined, ambiguous labels, options valued, agreement of the natural and forced picks with the network's candidates, all counted.
2. **The dose.** For T in {0.01, 0.025, 0.05, 0.10} and α in {0.25, 0.5, 1}, build the target from one roll and score its expected gain over the teacher on the other roll, then swap. Read beside it the change in pass probability and the movement of the policy where the rule fired, where it did not, and on floor windows. The dose is the gentlest within one standard error of the best gain.
3. **A disposable fit** on nine tenths of the deck pairs at that dose: does the network learn the target on the held-out tenth, by the values of its own top picks there, without moving the anchored factors?

**Phase 0 stops the pilot** if no dose shows a positive gain across rolls, or the fit does not learn the target on held-out pairs. It costs about one GPU hour and no generation.

### The games

- **5,000 games of `iter-405` with lookahead on priority options only,** without the carry, on fresh seeds (2,500 a seat against the plain heuristic). The second stage is off, so the lift that is read is the lift of what is taught.
- **The same 5,000 games without lookahead,** for the lift's re-read and for nothing else. They are not trained on: up to the first change the two games visit the same states, and half the searched windows would be given two targets (Neon).
- **The anchor's other windows** come from the 32 teacher stores of the scorer pilot, which are on fresh seeds and are already on disk.

### The fit

- **Model weights only, a fresh optimiser, weight decay zero, the ability projection at the pointer frozen** (it is zero in `iter-405` and v2's pilot does not read it).
- **Learning rate and steps** are chosen on a development fold of 20 of the 200 deck pairs, both seats and both versions of a seed in one fold: the earliest checkpoint within one standard error of the best held-out gain that keeps the anchored factors and the pass rate inside limits set in Phase 0. The recipe is frozen before any read.
- **Stops before any read:** a large rise in pass probability on anchored choices, first-attempt vetoes doubling, or a rise in capped games on a 500-game shakedown.

### The reads

Every read is on the pin's jar, without the carry, against the plain heuristic, on two fresh seed bases of 5,000 games each (10,000 pairs; a paired standard error near 0.47pp, and perhaps 0.40).

| read | what it is | cost |
|---|---|---|
| the lift | the generation's lookahead games minus its plain games, 5,000 pairs | in the generation |
| the treatment | treatment minus `iter-405`, 10,000 pairs | 1.8 h each side |
| the head to head | treatment against `iter-405` at one table, 5,000 games a seating; run only if the paired read is +0.3pp or more | 3.7 h |

A pass costs about 13 box hours (1 offline, about 4.3 of generation, about 1 of fit, 3.6 of paired reads, 3.7 of head to head), before a shakedown. A stop at Phase 0 costs about 1, a stop at the lift about 5, and a fail about 9.

### The lines (proposed; written before anything runs)

1. **No object.** If the priority-only, no-carry lift is under t = 2, the lift is unconfirmed at this size and nothing is fitted. A true lift of +1.2pp would be missed about four times in ten.
2. **Pass.** Treatment minus `iter-405` is +1.0pp or more. The engine's values train into the network at this size, and the charter's test of the three sources starts with the engine.
3. **Fail.** Treatment minus `iter-405` is under +0.3pp. This is a decision to put this recipe aside, not a proof: a true gain of +1.2pp reads under +0.3pp about 3% of the time.
4. **Unclear.** Between the two the pilot is inconclusive at this size. The user chooses between one doubling of the paired read to a fixed 20,000 pairs, judged on lines 2 and 3, and moving on with the question open. There is no second doubling.
5. **The head to head is reported beside the lines and decides nothing by itself.** A loss at t ≤ −2 suspends a pass until it is talked over.

**What the lines can resolve.** At 0.47pp, a true gain of +1.2pp passes about two times in three; a true gain of zero passes about 2% of the time and fails about three times in four. Both reviewers reproduced these figures.

## What has to be built

- **An `AnvilNet`-to-`AnvilNet` factor loss** with combat anchored (the scorer's loss skips combat for an `AnvilNet` student), a checkpoint that the server loads and that keeps the allocation fit, and a test that the switched-off trainer leaves every parameter unchanged.
- **The tilted target** through `search_join.py`, which today drops every window where the rule fired; the mass-keeping form above; unique labels only.
- **The loader:** forced single-option asks and veto retries kept out of the priority examples; five games a deck pair; folds by deck identity.
- **The offline evaluator** of Phase 0 (gain across rolls, the top pick's value on held-out pairs, pass rate, anchored divergence).
- **The generation script** (`final_read.py` with the priority-only search flags and `--no-carry`, then ingest), the round's script, and the arm file. The close report cannot yet express a rule on two seed bases.

## What is open for the user

- **Lookahead on priority options only.** GPT would keep the 12-05 recipe for the games and teach its first-stage values, as a partial transfer. Neon would drop the second stage. This draft follows Neon, since the lift then measures what is taught and the games cost less.
- **The same-seed plain games are not trained on.** GPT would keep them as anchors; Neon would not. This draft follows Neon.
- **The head to head beside the lines.** Neon would make it a second condition of a pass; GPT would keep it apart, as here.
- **The lines,** and the fail at +0.3pp in particular. GPT's stricter form fails only when the read excludes +1.0pp, near +0.06pp.
- **Phase 0 on the 12-05 games,** which the first draft kept for choosing the temperature alone.
- **The option-identity fault in the fork** is worked round here by dropping ambiguous labels. A fix in the search changes what lookahead does and is its own item.
