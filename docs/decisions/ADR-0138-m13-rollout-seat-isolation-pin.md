# ADR-0138: The Monte Carlo rollouts' model seat plays the heuristic; the candidate pin `24598437de`

- **Date:** 2026-11-30
- **Status:** accepted (the user, 2026-11-30)
- **Design-doc anchor:** §9 of anvil-design-v2.md (fork discipline); [ADR-0135](ADR-0135-m13-build3-arms.md), item 5

## Context

A Flat Monte Carlo rollout copies the game. In the copy, the model's seat kept its bridge and had no observation, so the server declined its asks and the seat passed. The Monte Carlo opponent planned against a player who never acts. `m13-control/iter-000` counted 33,503 such declined asks in 480 games; the first-iteration gate halts on them (32,277 on `m13-mergeproof`, 11-30).

The fork branch `audit-stage-a-split` (tip `24598437de`, on the pin `68168fb214`) holds seven commits:

- A simulation copy with no observation session and no search directive never reaches the bridge; its model seat plays the heuristic.
- The mode gate's play test leaves the game's RNG, AI memory and targets alone.
- Every priority option says whether a cast plan's X acts on it (`"x"`).
- A copy's crew and saddle lists hold the copy's cards, mapped by id; a member that is gone is left out.
- A copy counts what it leaves out by kind (`GameCopier.NoCounterpart`); the census writes a `copy_skips` row for a game that made copies.
- `CopierStateTest` gains the crew cases and an original-untouched case. `McRolloutBridgeIsolationTest` is corrected in its setup.

## Decision

**The branch is not a boundary for heuristic games, and it is a boundary for games with a bridged seat against the Monte Carlo opponent.**

- **Forkcheck: 500 of 500 trace hashes identical to the era's baseline** (`data/forkcheck/run-20261130-pin-a2`), copy fidelity 467 clean and 33 divergent, as on the pin.
- **The 96 Monte Carlo games with heuristic seats only are identical on the pin's jar and the candidate's**, 96 of 96 (`data/runs/pa2-mc-pair.json`). No seat is bridged there, so the isolation has nothing to act on. The M13 plan expected these games to differ; the plan was wrong about the instrument.
- **`iter-405` reads 0.4980 ± 0.0071 against the Monte Carlo opponent on the candidate jar** (5,000 games, 8 rounds, network alone, the 0.5099 read's seeds). Paired on seed with the 0.5099 arms it is −1.42 ± 0.55pp (4,848 paired games, t −2.57). Against its plain-heuristic arms it is −10.36 ± 0.78pp (was −9.12 ± 0.78).
- **What the −1.42pp covers.** The 0.5099 arms were played on `forge-m13-mc-switch.jar`, before Build 1's copier fixes. The difference therefore holds those fixes and this branch together. It is an upper bound on what the passing seat alone cost the opponent, and it is small.
- **Tests.** `CopierStateTest` 8 of 8 and `McRolloutBridgeIsolationTest` 1 of 1, each run alone.

The plan's paired read of the Monte Carlo opponent against the plain heuristic on both jars is not run. It plays heuristic seats only and would repeat the same games (the user, 11-30).

**The copier's skip counts, first full report** (1,934,962 copies in the 4,995 games):

| Kind | Count | What it is |
|---|---|---|
| `unmapped_ability` | 1,126 | an ability on a stack the copy did not carry; the rollout fails and the heuristic's choice stands |
| `unmapped_card` | 544 | the open "Couldn't map" class: a card the copy does not have; the rollout fails |
| `crew_member` | 86 | a crew member no longer in the game, left out; before this branch each failed the copy |

No remembered-token, departed-player or effect-source skip occurred.

## Consequences

- **Landed 11-30 on the user's word:** the branch is merged to the fork's `master` and pushed; the pin is `24598437de`; the serving jar is `data/runs/m13-pin-a/forge-audit-a2.jar`; `scripts/m13_arms.sh` and `scripts/m13_promo_read.sh` default to it; the state table and [fork-lineage.md](../design/fork-lineage.md) have their rows.
- **`iter-405`'s day-zero against the Monte Carlo opponent becomes 0.4980 ± 0.0071.** No Monte Carlo figure of an earlier jar compares with one on this pin. The second control and the soft-target arm are read against it. The Monte Carlo legs of search off's and the first control's promotion reads stand as read, on the old jar on both sides.
- **Games against this opponent are slower.** The median game took 50.1 s against 36.6 s on the old jar, since the rollouts' model seat now plays. The Monte Carlo share is 10% of an arm's games; the second control's first iteration will show the cost in generation time.
- **The first-iteration gate's bar** is confirmed on one iteration on this jar before the second control launches (the M13 plan). The declined asks should fall to the "nothing to decide" class or to none.
- **Routed.** The 544 unmapped cards and 1,126 unmapped abilities are now sized per kind; the asking site is no longer printed, so tracing one needs `-Danvil.crash.trace`. They go to the upstream worklist's copier tiers with these counts. The `"x"` flag is inert until the X mask of `audit-arms` reads it.

## Addendum 2026-11-30: the gate passes on this pin

One loop iteration of the control recipe on the pin's jar (`m13-gateproof`): the generation server declined no ask (32,277 on the old jar) and counted no model error (779). The "nothing to decide" asks of ADR-0135, item 5, are closed by this pin. The first-iteration gate's default bars stand for the second control. Generation took 4,305 s against 4,267 s. The iteration's copies (237,473, most of them search copies) left out 531 unmapped cards and 7 unmapped abilities.

## Addendum 2026-11-30: the reference arms' fork-commit label

The `iter-405` arms read on this pin (`data/runs/pamcckarm-s{0,1}-20261130-103806`) record fork commit `68168fb214` in their manifests and stores. They were played on `forge-audit-a2.jar`, built from `24598437de`. The harness records the fork checkout's HEAD, and at 10:38 that was still the earlier pin; the jar was a snapshot of the branch. The games are this pin's and the label is wrong. It is not rewritten: a reader who filters stores by fork commit finds these under the old one. Runs launched after the pin moved record `24598437de`.

## Addendum 2026-11-30 (late): the pin is a boundary for plain-heuristic reads too

**The Decision's first line was too narrow.** It called the branch a boundary only for games with a bridged seat against the Monte Carlo opponent. The branch also makes the mode gate's play test leave the game's RNG alone, and that changes every served game with a mode window.

- **`iter-405` reads 0.5982 ± 0.0069 against the plain heuristic on the pin** (`m13-ref405-pin`: 5,000 games, network alone, the 0.6064 read's seeds, quiet box). Paired with the 0.6064 arms on seed it is −1.05 ± 0.33pp (4,955 paired games, t −3.17; 109 games up, 161 down).
- **On held-out precons it reads 0.4092 ± 0.0070**, level with the 0.4078 arms: +0.12 ± 0.27pp paired.
- **What the −1.05pp covers.** The read ran on the `m13-control2` tree, so it holds the jar and that tree's two model corrections together. A same-seeds read that changed the tree alone (`m13-c2-same`) moved 3 winners in 200 games; this one moved 270 in 4,955, about four times the rate. Most of it is the jar's. How often a served game differs from itself is not measured, so the split is not exact.
- **Consequence.** No plain-heuristic figure from a jar before this pin pairs with one on it. The second control's promotion read pairs with these arms (`promo-i405pinarm-*`, `promo-i405pin-pcarm-*`) and with `pamcckarm-*`. Search off's and the first control's reads stand: both sides of each were played on the earlier jar.
- **Under the scoring rule of ADR-0135's late addendum** (a rules draw a half, a capped game not a win, a crash void) the three references read 0.5982 plain, 0.4095 precon and 0.4985 against the Monte Carlo opponent. The paired figure against the old plain arms is −0.96 ± 0.33pp: 12 crashed games leave the old arms.
- **The old plain arms crashed 12 times in 5,000 and the pin's none.** Not traced.
