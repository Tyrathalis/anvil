# v2 value architecture sketch: a full-visibility critic, a student, and an action-value head

**Doc status:** living · sketch of 2026-12-09 from the M13 scoping session: the considerations to carry into the v2 boundary's scoping; nothing decided or scheduled · **The contracts agreed 12-15 govern where they differ from this sketch:** the outcome's scoring is [ADR-0141](../decisions/ADR-0141-outcome-contract.md), and the bridge, the store, the model and the training sources' interface (a direction on the scores and a weight, not a target and a weight) are [v2-contracts.md](v2-contracts.md).

Evidence is in the [M13 running record](m13-running-record.md) (12-07 to 12-09) and [ADR-0125](../decisions/ADR-0125-value-head-track.md).

## The design in one paragraph

Three parts, each trained by a regression loss. A full-visibility critic predicts the win probability from the whole game state. A student value head predicts the critic from the acting player's own observation. An action-value head scores each candidate at a decision by the critic's value of what follows, and the policy acts on those scores. The user's reason (12-09): a loss is a more precise thing to measure and push on than a winrate, and the three parts make one coherent architecture, if the critic can be made strong enough.

## What it would replace

The value anchor and its bank, the outcome-based value targets (V-trace's), and the outcome-minus-value advantage of the present policy gradient. On the search-off recipe the allocation machinery is already idle.

## Considerations

1. **Something has to judge actions, not states.** A value head scores a position. Three routes give a score per candidate: a bootstrapped advantage (the value after the action taken, minus the value before; it scores only the action played), an action-value head (one predicted value per candidate, regressed onto the critic's value of the position that followed), and forking each candidate (the search, at about five times the worker time). The action-value head is the one this design means. It is the amortized advantage head that [ADR-0119](../decisions/ADR-0119-value-function-first-before-the-big-run.md) deferred and ADR-0125 folded into layer 3.
2. **The training signal comes from the critic directly.** The critic never serves, so training may use it at full strength. The student is for serve time only: the search's leaf, Ante, any value needed with the opponent's hand hidden. The action-value head makes the student unnecessary for choosing actions.
3. **The critic has its own tower.** `m13-critic-2` is `iter-405`'s value path fine-tuned, with weights moved about 3%. A critic everything rests on has its own capacity and no latency limit. It is told who the opponent is: on decisive self-play games the critic trained on the arms' mixture of opponents reads 0.8 points high in every cell, and the one trained on self-play alone 0.3 (record, 12-09 15:35).
4. **The critic's loss constrains differences between consecutive positions.** Outcome regression alone does not, and advantages and action values are exactly those differences. This was bar 3's failure. Its measured form (Neon, 12-09): after a pass the critic's value drops for one window and returns within three, 1.6 points when a land was left unplayed, and a low λ keeps the drop and discounts the return. A consistency term in the loss is the candidate fix and is untested. A naive penalty on step-to-step differences would also flatten real swings; the target has to be a stopped-gradient multi-step one. The table of offsets by phase of 12-09 is withdrawn: it was fitted to three capped games.
5. **The critic tracks the current policy.** It is the value of whoever generated its games. In a loop it trains on a rolling window of recent iterations, weighted by recency, and never on an offline mixture of arms.
6. **The stop-gradient between the value head and the trunk is reopened.** The value head was cut off from the trunk when its targets were single outcomes. A student with low-noise targets may be a useful shaping signal for the trunk. This is an arm, not an assumption.
7. **A hidden-card head is the same pattern.** The gap between critic and student is what the hidden cards are worth. Predicting the opponent's cards from full-visibility labels is another teacher and student pair, already routed with Tutor in the [M13 plan](m13-plan.md).
8. **An action value regressed onto the critic's value of the next position is the λ = 0 limit of bootstrapping** (Neon, 12-09), where the one-step drops of consideration 4 are largest. The target has to reach further: the critic's value at the end of the turn or a λ-return, mixed with the outcome. Which target tracks rollout truth is the first thing to measure.
9. **The policy does not act on raw action values.** In a window of fifteen candidates one is played and fourteen get no target, so the highest score is often an extrapolation (Neon, 12-09). The usual defences are an improvement step anchored to the current policy, a pessimistic pair of heads, and a slowly moving target critic.
10. **One outcome contract.** The policy trainer scores a capped game 0 for both seats and the critic trainer leaves such games out, so the critic reads 0.5 where the trainer's outcome is 0 (confirmed 12-09). Critic, student, action values and the policy's reward read one definition.
11. **The real outcome stays in the target.** The policy will exploit whatever the critic gets wrong; a bias toward casting is the example on file. The outcome keeps some weight in the target, and the rollout audit (invariant 4) stays the standing check.

## Pushing the policy's exploitation back into the critic

The user's aim (12-09): when the policy exploits a mistake of the critic's, that should correct the critic. Part of this is free and part needs building.

- **Free, if consideration 5 holds, and only in one direction.** A policy that leans into an overvalued kind of position makes that position common in the next iterations' games, where its real outcomes train the critic down. An undervalued kind of play does the opposite: the policy stops visiting it and the critic never sees the outcomes that would correct it (Neon, 12-09). That side needs an entropy floor, fixed reference opponents, and forks spent on uncertain pairs as well as on the largest claimed gaps. The loop corrects itself at the speed the critic follows the policy, so the rolling window and the critic's update size set how long an exploit lives.
- **Sharper: spend truth where the claims are largest.** The action-value head names the decisions where it claims a large gap between two candidates. Those are the windows to fork and play out, both candidates to the game's end with paired seeds (the pair fork of 12-08, branch `fb-pair-outcomes`). The rollouts either confirm the gap or give the critic a labelled error at exactly the place the policy is about to exploit. This is the finder the pivotal-decision candidate lacked, and it is invariant 1 applied to the critic: the engine adjudicates the claim.
- **A meter.** The critic's value minus the outcome, by cell and by how far the policy has moved toward that cell since the critic last trained on it. A cell that grows on both is an exploit in progress.

## Decisions with many candidates

A window can hold thousands of joint choices: four permanents from twenty distinct ones is 4,845 sets. The action-value head does not score them jointly.

- **The decision is already taken one pick at a time.** The policy's decoder is an autoregressive pointer. The action-value head follows it: at each pick it scores the remaining candidates, given the picks so far. Four from twenty is at most 74 scores (20 + 19 + 18 + 17), not 4,845.
- **Every pick in a selection regresses onto the same target,** the critic's value after the whole selection resolves. A partial selection's score then means the value of finishing it as the policy would.
- **Identical permanents are one candidate,** as the present deduplication has it, and picks are taken in a fixed order over candidates so that one set is not learned as 24 orderings.
- **Attackers and blockers** take the same shape: one creature at a time, in or out.
- **What it costs.** A score for a partial selection is harder to learn than a score for a whole action, since it has to stand for the completions it leads to. Whether the early picks carry usable signal is a thing to measure. The pair fork's 503 points cannot measure it: each is a single first-main option pair.
- **The objection (Neon, 12-09), not settled.** Attackers and blockers are valuable in combination, so a score for one creature is an average over what the present policy does with the rest and moves whenever that changes; payments do not decompose land by land and stay a choice among whole payment classes. Its alternative: keep the one-pick-at-a-time decoder and train it with one advantage for the whole decision, or sample a few complete sets and score those. Its first measurement: on stored attack, block and multi-pick windows, how much of the critic's change in value the first pick alone predicts against the whole selection.

## What is measured, and what is not

- Measured: the critic ranks contested positions 0.105 ± 0.024 better than the served head and is calibrated. Its bootstrapped advantage is biased, whether trained on the arms' mixture or on self-play alone. As a plain baseline it cuts noise 6%.
- Measured 12-09 and 12-10: on a fresh on-policy set the bootstrapped mean is resolved and is not shown to lie along the outcome's gradient. An action-value head on the frozen trunk does not rank options better than the policy. A consistency target scales the bootstrapped bias down by a third and leaves its direction. The sections at the end hold the figures.
- Not measured: a student distilled from the critic, read on fresh rollout truth. An action-value head with a separate state-value term, a trained trunk or a loss on pairs. A consistency target at full weight without `--cap-as-loss`. Whether any loss on these tracks strength.

## The decision surface: what is missing and what could be one mechanism

Raised by the user at the same session. The coverage ledger is the design doc's §3d′ (as of 11-16; its traffic figures are a July census on the Duel Commander pool). Nothing here is decided.

**Scoring every candidate is cheap.** A pointer head already produces one number per candidate in a single forward pass. An action-value head is the same computation trained by regression, so every valid candidate in a window is scored at no extra cost, one pick at a time for selections.

**Decisions the model does not make,** by traffic: payment composition (189 a game; a trained head is on file and withheld after five served heads read negative), resolution-effect payments (about 54) and the convoke, delve and combat-cost cousins (about 28 where live); attention and stops (about 39; the engine's auto-pass decides which windows the model is shown); colour picks (about 17); replacement and static ordering and counter-type picks (about 9 each); targets through the generic choosers and divided amounts (under 1); card naming; the untraced class (piles, play or draw, opening-hand Leylines, resolution-time confirms). Concession is answered by neither side.

**Consolidation to weigh.**

- **One option scorer.** The priority pointer, the target decoder, the option-set decoder (five surfaces already), attackers, blockers, the yes/no head and the number head each ask the same question: which of these listed candidates, given this state and this asking callback. With an action-value head that is one function, score(state, context, candidate), and a surface is only its list of candidates and its context.
- **The small missing surfaces ride it.** Colour, type and counter picks, replacement ordering, piles, play or draw and the confirms are each "pick one of a short list". They need enumeration and a representation of the candidate, not a head of their own.
- **Dead weight goes.** The plan and schedule heads (the loop config prune, already routed), the allocation head if search stays off, and the payment head's parameters if it stays unserved.
- **Stops are the largest gap in kind.** They decide what the model is asked at all, so they are a design item of their own and not a row for the option scorer.
- **Payments last.** They are the most traffic and the worst record. A reason to expect better under this design: the choice would be learned by regression onto the critic's value, not from a policy gradient on a decision with almost no outcome signal. The design doc's §3c still holds: ask only where the engine flags the choice as consequential, over classes of payment.
- **The attribution rule.** "One decision mechanism per milestone" exists because attribution died at two. A v2 retrain from a fresh network changes every surface at once, so its attribution has to come from the ladder and the per-tag reads with a surface's mask closed, and an untrained surface is never served (the payment head's 2.6-point lesson).

## The direction the user set (12-09), and the session's conditions on it

**The user's aim.** v2 is a fundamentally simpler model: complete by default, so the heuristic answers nothing except where control is handed over by an explicit choice, and trained against a focused loss. Since v2 partly starts over, it should do so in the most canonical form available. Attribution by surface is given up knowingly for that.

**The session's reading: viable, on three conditions.** None is decided.

1. **The architecture and the training method are kept separable.** A single option scorer over every engine question is mostly engineering and carries little research risk. Training it by regression onto a critic is a research bet that this week's evidence leaves open. The scorer's outputs can be read as logits, so the same network trains under the present policy gradient. If the critic fails, v2 keeps its architecture.
2. **The first rung is equivalence.** The v2 network is first distilled from `iter-405`'s games until it matches `iter-405` on the pin. That is a loss with a known target, it is the first step of the ladder, and it separates "the new architecture lost strength" from "the new training lost strength".
3. **Two cheap gates before the critic becomes the keystone.** A student read on fresh rollout truth, and an action-value head fitted offline on existing stores and scored against the pair fork's 503 points: whether the gap it claims between two options predicts the gap the rollouts found.

**Complete by default, concretely.** The bridge refuses by default: every engine callback is routed to the model as a list of candidates unless it is on a written handover list. The list starts with payment composition where the engine does not flag the choice as consequential, and card naming. Most of the work is in the fork, enumerating each callback's candidates, and it is a dataset boundary.

## How v2 would be built (the user, 12-09; not scheduled)

- **Scope leans inclusive,** so that v2 is coherent and complete enough to be tested as a whole.
- **The work runs in parallel.** A supervising session starts several sessions, one per piece. The session's notes on that: the contract between the pieces (the candidate-list schema the bridge sends and the scorer reads) is fixed by the supervisor before any piece starts, since every piece depends on it; two sessions never write the same files, and the fork has one writer at a time; code can be written in parallel, but the box has one GPU and its runs go one after another.
- **Loss is the working target; winrate and rolled-out win chance stay the calibration.**
- **Keeping the critic and the policy from degenerating against each other** is named as one of the hard parts.
- **Whether M13 closes shortly or does more first** is open, and is a question for Neon's review.

## The completeness requirement (the user, 12-09)

- **The model can do everything itself.** Every decision the engine asks of the seat has a path into the model and is trainable. The model can run a whole game with no heuristic behind it.
- **Serving with the heuristic is a choice, not a gap.** A decision may be handed to the heuristic in serving, and even in training, where that is the better trade. The handover is written down, counted in every game, and can be switched off.
- **The surface is declared complete only after the hidden paths are found.** The heuristic decides some things without any callback being asked (additional costs, through `AiCostDecision`), and the engine short-cuts some asks for AI players. An audit of the fork lists every such path before the surface is called complete.

**The audit's first pass (12-09, [filed](../ops/decision-surface-audit-2026-12-09.md); mostly unverified).** What it adds to §3d′:

- About 53 player-controller methods are real decisions answered by the heuristic. Most are a pick from a short list: optional "you may" effects and optional replacements (about 10 a game together), colours, counter types, which replacement applies, piles, votes, play or draw (forced: the seat always plays first), opening-hand actions.
- **Decisions with no callback.** Every additional cost of the seat's own spells (sacrifice, discard, exile, tap, counters: about 25 cost types with a real choice); keyword costs with a count (multikicker, replicate); the split of divided damage (forced even); targets of the seat's mandatory triggers and of charm modes.
- **Filters before the model sees its options.** Only one optional-cost variant of each ability is offered, chosen by the heuristic (kicker, buyback); alternative costs are hidden when the base cost is payable; payability runs through the heuristic's auto-payer, which carries reservation and worth judgments; a failed-cast memory removes options.
- **Truncations.** A number answer stops at 17. A set answer stops at 12 picks, and ordering or damage windows with more than 12 items go to the heuristic. A single pick cannot be declined, so the model cannot fail to find.
- **Overrides after the model chooses.** The heuristic can veto a chosen cast, drop attackers it judges unpayable, and re-plan a cast for splice.
- **A decline is a random answer.** When the server declines a window the bridge answers with its local echo, which is random for most surfaces, not the heuristic's.
- **Two overloads bypass the bridge and the census both** (`chooseNumber` and `chooseBinary` with parameters).
- Not covered: the 150 or so per-effect AI classes one by one, traffic counts, and twelve items the audit lists as unsure.

## Inputs that are cut or compressed (raised by the user, 12-09)

To be gone through with the audit before the v2 structure is signed off. Read from the code on 12-09; none is measured for how often it binds.

- **Rules text is not cut, it is compressed.** Each card's whole text goes through a frozen text embedder (`anvil/encoder/__main__.py`, Qwen3-Embedding-4B) and arrives as one vector a card, with one more vector for each ability. The embedding code sets no length limit; that card texts sit under the embedder's own limit is assumed, not checked. The model never reads the words, and a candidate's ability vector passes through a 64-wide projection (`cand_abil_proj`).
- **Cut by a fixed size:** the last 8 action records as history (`HISTORY_K`), the top 8 stack entries (`STACK_K`), 4 target slots (`T_MAX`), 12 for a combat count and for a set answer (`COMBAT_COUNT_MAX`, `SURF_MAX`), numbers at 17 (`X_CLASSES`), 8 entities of a payment plan (`PAY_SET_K`).
- **Does text fidelity matter?** It does more than identify a card: giving unseen precon cards their text was worth +12.80 ± 0.72pp with no training ([ADR-0130](../decisions/ADR-0130-m13-held-out-precon-read.md)). Inside the pool each card also has a learned row of its own, so the text matters most for cards the model has not trained on, which is what pool growth is.

## Learning card effects from state changes (raised by the user, 12-09; not scheduled)

The idea: the model predicts what an action does to the state, and a card's effect embedding is learned from the changes it is seen to cause. "Learned dynamics" and "the learned ability encoding" are on the plan's re-deferred list.

- **For.** It is a dense regression target with no outcome noise: every transition in every stored game is a label, and the engine supplies it exactly. It grounds a card's embedding in what the card does, which is what lets text carry over to unseen cards. It fits the action-value head: the value of an action is the value of the state it leads to, so a predicted next state is the natural input to that score.
- **Against.** The engine still resolves everything, so nothing depends on it for correctness. A full next state is not predictable: draws, hidden cards and the opponent's choices sit between two of a seat's windows. A prediction in a learned latent space can collapse without care. It is one more thing in a v2 that is already wide.
- **The form the session would weigh.** Not a world model. An auxiliary loss on the trunk: predict the engine-labelled, structured change an action causes by the time it has resolved (zone moves, life, counters, tapped state), restricted to what follows from the action itself. It is separable from the rest of v2, like the training method.
- **Its test before it is built in.** Offline, on stored games: whether the auxiliary loss improves the critic or the action-value score on fresh rollout truth, and whether it improves either on cards held out of training.

### Decided 12-09: the next-event head is left out of v2 and v2 is made ready for it

The user's decision. The head is not built in v2's first whole test. Two things are in v2's scope so that adding it later fills a slot and reworks nothing.

- **The interface is one question.** From the seat's point of view, what is the distribution over the next event? A card going on the stack is a near-certain event; the opponent responding is an uncertain one, and the head puts probability on it. Limiting scope means limiting which event types are scored, never a separate mechanism for the predictable ones. Predicting the opponent's next action without seeing their hand has the same teacher-and-student shape as the value side.
- **v2's stores keep what the labels need.** v2 is a dataset boundary. The stores hold the engine's event stream between a seat's windows, the opponent's actions included. Today's stores hold decision snapshots and no events between windows (Neon, 12-10; not rechecked here), so the event record is new work at the boundary.
- **Its entry condition** is the offline test above: it improves the critic or the action-value score on rollout truth, and it helps on cards held out of training.

### Measured 12-09: an action-value head on the frozen trunk does not rank options better than the policy

Gate 3 ([record](m13-running-record.md), 12-09 18:26). A head of the pointer's shape, fitted by regression on the taken candidate with the trunk frozen, correlates with rollout truth at +0.117 ± 0.049 on 466 pair-fork points; the policy's own log-odds read +0.172 ± 0.040, and the ceiling is 0.818. A head regressed on the game's outcome reads the same as one regressed on the critic (+0.128 ± 0.049). The heads fit their targets well on held-out games, so what is missing is the difference between two options at one window, which the taken-candidate loss never asks for directly. It does not test a trained trunk, a head given the candidate's resulting state, or a loss on pairs.

### Measured 12-10: a consistency target keeps the critic's ranking and removes a third of the bootstrapped mean's rise

Gate 2 ([record](m13-running-record.md), 12-10 00:50). The self-play critic retrained with half its loss on a stopped-gradient 8-step λ = 0.9 target ranks as well as before (contested Spearman 0.426 ± 0.038 against 0.415 ± 0.038). The rise of the trunk's squared mean gradient from λ = 0.97 to 0.8 falls from +1.055e-05 to +7.13e-06 ± 5.8e-07, a ratio of 0.68 against a pass line of 0.5. The target is cheap and does no harm, and it does not make a bootstrapped advantage safe to train on. One weight was run.

### Neon's review of 12-10: what it changes in this sketch (not decided)

[Review](../ops/neon-gates-review-2026-12-10.md). Its checks of the two gates narrow what they show. Gate 3's head had no separate state-value term and most of its rows trained only the pass head, so it tested one weak form of an action value. Gate 2 changed two things at once and its target cannot penalise a short dip. Both results still point the same way: a critic fitted to single trajectories is mostly a state value, and its differences between options at one window are small and carry a known bias after a pass.

Neon's proposal keeps the architecture (one option scorer, complete by default, the clean retrain ladder, the event record) and changes the target. The scorer's outputs are policy logits. Rung 1 is supervised: match the present model on today's surfaces and the heuristic on the new ones. Later rungs add a whole-decision policy gradient at λ of 0.97 or more, distillation onto lookahead values where the engine has adjudicated the options, and a loss on paired rollouts. The full-visibility critic stays as a diagnostic, a miner for drills and a teacher for hidden-card heads. The pilot that decides the later rungs is whether lookahead's +2.32 ± 0.55pp on `iter-405` distils into the network alone.

Two facts it found bear on v2 directly: `cand_abil_proj` is zero in `iter-405`, so the pointer has never read an ability's text; and M13's generation appears to have run with the heuristic's mode gate on.

### Decided 12-10: one training signal at a time, with three sources built to be swapped (the user)

v2 does not train on a sum of policy-improvement terms. Three sources are set up behind one interface, one is chosen to train on after testing, and the choice can change later as the sources are measured again.

- **The outcome.** The whole-decision policy gradient of today's recipe, at λ of 0.97 or more.
- **The engine.** Values for the options at a window from lookahead or paired rollouts; the two-option pair loss is this source's two-option case and is not a separate term.
- **The full-visibility critic.** Kept as a source even though it failed gates 2 and 3 in their first form. It returns as a candidate when a critic shows no dip after a pass and ranks the pair-fork points better than the policy.

What this asks of the build: each source yields the same thing for a window, a target over that window's options with a weight, so the trainer's loss does not change when the source does. Regularisers (the anchor to the previous checkpoint, the entropy bonus) are not sources and stay. The supervised first rung is unchanged. The test that picks the first source is not written yet; the lookahead-distillation pilot is its first piece.

### Decided 12-10 and 12-11: the charter decisions of the full audit (the user)

The ten decisions are the [full audit](../ops/decision-surface-audit-full-2026-12.md)'s list. Each line says whether the user decided it or accepted the session's lean without discussion; the [record](m13-running-record.md) has the talk (12-10 23:22 to 12-11 00:45).

1. **The handover list starts empty (decided).** Payment is in v2: built and trained at rung 1 by imitation, one pick at a time through the option scorer, with the colour of produced mana, floating mana, convoke and delve as picks in the same sequence. Card naming is in, after a check of whether Forge's naming heuristic reads the opponent's deck. A handover is a serving switch decided by a read with that surface's mask closed. This replaces "Payments last" and the two-entry list above.
2. **Optional-cost variants become mask options (lean accepted).**
3. **One-option asks are not shown to the model and are stored as counted non-decisions (lean accepted).**
4. **History is a filtered list of events, by turn (decided in outline).** It holds the events the snapshot cannot show. Revealed cards are carried as known cards in the observation or by the hidden-card head; which is open. The store keeps the whole event stream. The event record's length is not measured.
5. **Pass-only priority asks are skipped at the bridge, counted, and stored as non-decisions so the value side keeps its positions (the user's lean, not objected to).** Stops stay a design item of their own.
6. **The mode gate is off and the model aims its own modes' targets (decided).**
7. **v2 reads ability text at the pointer; the pilot does not (lean accepted).**
8. **A decline option wherever the engine allows one (lean accepted).**
9. **The four missing store records are added at the boundary (lean accepted),** with the fields the no-stack read asks for (registry `O-066`).
10. **No fixed caps.** The scorer decodes an answer of any length and a number of any size. Three cuts are enforced in the fork and are removed there (orderings and damage windows above 12, the history ring of 8); the fork gains a range check on a number reply and the legal maximum of X (a subagent's reading, record 12-11 00:20).

**The masks are the project's own (the user).** A mask is the engine's legality: it never hides a legal option and has no side effects. Payability is a feasibility check built on the payment's own enumeration, with the engine's refusal and a rollback, counted, where the check is not exact. The heuristic's auto-payer is the cross-check. The silent decline of an unpayable trigger cost, the cost picks with no callback and the dropped static trigger are the same family and go with it.

**An upstream merge is part of v2's setup (agreed).** It comes after both pilots read and before any v2 fork work. Upstream was 260 commits ahead of the pin's base on 12-11.

