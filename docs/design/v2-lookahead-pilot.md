# The v2 lookahead-distillation pilot: does lookahead's lift on `iter-405` train into the network alone?

**Doc status:** living · the third of [ADR-0139](../decisions/ADR-0139-m13-closeout.md)'s three pre-charter pieces (registry `O-010`); **a draft of 2026-12-13, written by the session while the scorer pilot's head to head ran; nothing in it is agreed and nothing is built or launched.** Its lines are the session's proposal and wait on the user and on two reviews.

The pilot asks one question: when `iter-405` is trained toward what lookahead prefers at each searched window, does the network alone get stronger than the same network trained the same way without lookahead's values? The answer picks whether the engine is the first of v2's three training sources ([sketch](v2-value-architecture-sketch.md), "one training signal at a time"). It also carries the question of M13's deferred soft-target arm (ADR-0139, decision 4).

## What is known

- **Lookahead lifts `iter-405` by +2.32 ± 0.55pp** against the plain heuristic (4,997 pairs on the 11-07 seeds, jar `24598437de`, served with the carry on; [record](m13-running-record.md), 12-05 and 12-06). The pin `2d10c8b369` plays every game without `-forcebranch` as that jar did, and lookahead does not use `-forcebranch`, so the figure stands on the pin for that serving.
- **What lookahead is.** It runs in the fork. At the bridged seat's quiet main-phase windows an allocation head decides whether to search (`-searchalloc 0.01855 -searchfloor 0.1`). A searched window plays every non-mana option, pass included, on its own determinised copy for 2 paired rolls; the network plays each copy to the seat's next quiet window and the value head scores it. When the best option beats the natural pick by 0.10 of win probability the option is sampled from a softmax at temperature 0.025; otherwise the natural pick stands.
- **How often it acts.** In one worker's 27 games of the 12-05 read, 584 windows were searched (about 22 a game) and the rule fired on 35 of them (6%). The count is from one worker and is not checked at size.
- **What a searched window leaves.** One `ev:search` row with each option's value on each roll, the natural pick, the margin, and what was applied. The network's prior is not in the row and is recomputed from the stored observation. `anvil/training/search_join.py` joins rows to windows.
- **A searched game costs about 4.7 times a plain one:** 5,000 games took 4.9 hours with lookahead and about 1.05 hours without.
- **Earlier distillation toward the search lost strength or showed nothing** ([ADR-0111](../decisions/ADR-0111-m12-build4-search-distillation.md)). Training on acted windows alone collapsed toward passing. With a frozen-teacher anchor, full strength (weight 1, temperature 0.025) lost 7 to 9pp and a third of it read −0.7 ± 1.9pp, which resolves nothing. That trainer taught only the windows where the rule fired.
- **A caution carried from ADR-0111:** a search copy realises the directed option through the heuristic's planner, so part of an option's value is the heuristic's play of it. Whether that still holds on the pin is not checked.
- **The scorer pilot's lesson.** A fresh network distilled from `iter-405` reads about 0.7 to 1.2pp under it, which is half the lift this pilot looks for. Both reviews of 12-12 advise starting this pilot from `iter-405`'s own weights for that reason.
- **The two servings of `iter-405` are different functions.** The offline loader rebuilds no plan vector and no schedule tokens, so a network trained offline is trained as the no-carry function (`O-081`).

## The proposal

### One network, one trainer, one switch

- **The network is `iter-405`'s, from its own weights,** whatever the scorer pilot's head to head reads. The pilot's question is about the training target and not the architecture. A second arm on the scorer student is possible afterwards and is not in this plan.
- **Everything is served without the carry:** the games that are generated, the lift's re-read, and every read of a trained network. The offline teacher is then the served teacher.
- **The treatment arm trains toward a soft target on every searched window,** not only where the rule fired. The target over the window's options is the frozen teacher's distribution multiplied by exp(value / temperature), with the value the mean of the option's rolls. An option the search did not value keeps the teacher's probability. This is the sketch's engine source in its plain form: a target over a window's options.
- **Everything else is anchored to the frozen teacher:** every other factor of a searched window, and every window that was not searched, is trained toward `iter-405`'s own distribution, as the scorer pilot's trainer does.
- **The control arm is the same trainer on the same games for the same steps with the switch off:** the soft target is the teacher's own distribution at every window. It measures what fine-tuning on these games does by itself.
- **The comparison that answers the question is treatment against control,** not treatment against `iter-405`.

### The games

- **5,000 games of `iter-405` with lookahead, served without the carry, on seeds no read uses** (2,500 in each seat against the plain heuristic, the read's own form, about 4.9 hours). They should hold about 110,000 searched windows.
- **The same 5,000 games without lookahead** (about 1.05 hours). Paired with the first set they re-read the lift on the serving the pilot uses, at no extra searched games. They also give both arms windows from games where no search acted.
- **Neither arm trains on a game of an evaluation seed.** The 12-05 read's 5,000 games are on the 11-07 seeds; they are used for choosing the temperature and for nothing that is trained.
- **Not in the plan:** games played by the trained network with the teacher's lookahead labels on them. The scorer pilot's third round did not show that recipe's gain, and it would need a second searched generation.

### What is chosen before the fit, and how

- **The temperature and the target's weight are chosen offline on the 12-05 read's games,** before any trained network is read. The choice is the temperature at which the target's top option matches what the rule applied where it fired, and leaves the teacher's pick in place where the margin is inside the rolls' noise. The noise is read from the two rolls' spread.
- **The steps and learning rate are chosen on held-out divergence** from a short sizing fit of each arm, as in the scorer pilot, with one deck pair in fifty held out.
- **Nothing is chosen on a paired read.**

### The reads

Every read is on the pin's jar, without the carry, against the plain heuristic, on two fresh seed bases of 5,000 games each (10,000 pairs; a paired standard error near 0.47pp).

| read | what it is | cost |
|---|---|---|
| the lift | the generation's lookahead games minus its plain games, 5,000 pairs | in the generation |
| the control | control minus `iter-405` without the carry, 10,000 pairs | 2.1 h, plus 2.1 h once for the teacher on the new seeds |
| the treatment | treatment minus control, 10,000 pairs | 2.1 h |
| the head to head | treatment against control at one table, 5,000 games a seating | 3.7 h |

The whole pilot is about 17 box hours: 6 of generation, about 2 of fits, 6.3 of paired reads and 3.7 of the head to head.

### The lines (proposed; written before anything runs)

1. **No object.** If the lift's re-read is under t = 2, lookahead does not lift the no-carry serving at a size this pilot can chase, and nothing is fitted. The result is recorded and the question is talked over.
2. **Pass.** Treatment minus control is +1.0pp or more on the paired read. The engine's values train into the network at this size, and the charter's test of the three sources starts with the engine.
3. **Fail.** Treatment minus control is under +0.3pp. Lookahead's values in this form do not train into the network alone, and the charter does not assume the engine is the first source.
4. **Unclear.** Between +0.3 and +1.0pp the head to head decides: at t ≥ 2 for the treatment it is a pass. Otherwise the pilot is inconclusive at this size, and the user decides between doubling the games and moving on with the question open.
5. **A flag beside any of them.** If the control reads −1.0pp or worse against `iter-405` at t ≤ −2, fine-tuning on these games itself costs strength. Lines 2 to 4 still apply, and the flag is carried to the charter.

**What the lines can and cannot resolve.** At a paired standard error of 0.47pp, a true gain of +1.2pp (half the lift) passes about two times in three and fails about 3% of the time. A true gain of zero passes about 2% of the time and fails about three times in four. A true gain between the lines mostly lands in line 4. Neon's lines of 12-10 were a pass at +1.2pp and a fail under +0.5pp on 5,000 games, which that read's standard error of about 0.67pp cannot separate.

### Read beside the lines, not as lines

- **The drift instrument** (`O-084`) on each trained network's own read games: agreement with the teacher where it acts, by game, with repeats counted once.
- **Veto rates and capped games,** since ADR-0111's losing fits showed vetoes up five to seven times.
- **Whether the treatment's gain sits where lookahead acted:** the paired difference split by whether the teacher's lookahead game changed a pick.
- **The treatment with lookahead on** is not read. It would say whether the trained network still gains from search, which is a question for the charter.

## What has to be built

- **The trainer.** `scorer_distill.py` trains a `ScorerNet` student toward a frozen teacher by factor. It needs an `AnvilNet` student started from a checkpoint, and the soft target on searched priority windows through `search_join.py`. The older `search_distill.py` is not reused: it teaches only acted windows and names a stale ability table.
- **The generation script:** `final_read.py` with the search flags and `--no-carry` on fresh seeds, ingested with their search rows.
- **The offline temperature read** on the 12-05 games.
- **The arm file and the round's script,** as in the scorer pilot.

## What is open for the user

- **The lines,** above all the pass at +1.0pp and the fail under +0.3pp.
- **Serving everything without the carry.** The alternative is to keep the carry and accept that the offline teacher is not the served one.
- **The soft target on every searched window.** The alternative is the rule's own choice where it fired, which is ADR-0111's form with more data.
- **About 17 box hours,** one hour inside Neon's figure of 16 to 18.
