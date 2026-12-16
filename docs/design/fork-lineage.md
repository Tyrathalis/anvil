# Research fork lineage — every tip, newest first

**Doc status:** living · the research fork's commit chain with each tip's ADR-0025 proof (the current pin lives in CLAUDE.md)

Moved out of CLAUDE.md's state-of-record table on 2026-09-23 (the fluency pass); the cell as it
stood is in [status-archive.md](../status-archive.md) verbatim. Add a row on every fork commit that
reaches the pin. Checkout `../forge`; branch `master` (pushed; level with `origin/master`).

**How to read a proof.** Every tip below is ADR-0025-exempt unless its row says otherwise (behavior-identical on the game path):
the same seed set on both jars gives identical `forkcheck` trace hashes. The misses that recur are
known, not regressions:

- **20260969** — the standing seed (a crash in the previous era); misses on every run.
- **The identity-hash residual** — 20260739 / 20260744 / 20260853 occasionally flip; each proof
  replays the flipped seed on the same jar to the baseline hash.
- **Fidelity 451/48/1** — the merge baseline's (`run-20260916-merge-baseline`); tips from the alloc
  tip on match it.

Era 3 has none of these so far: its baseline reproduced 500 of 500 on a second pass, and seed
20260969 plays clean. Its fidelity was 439/60/1 at the baseline (`run-20261118-mergefix-baseline`)
and is 467/33/0 from the copier tip on; the mainline hashes are the baseline's.

"Scope" says where the change can act: *off* = flag-gated and byte-identical when off;
*recording* / *search-copy* / *serve* / *replay* = only on that path.

## Era 4 — engine `d39bff03e9` (upstream 12-15, [ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md))

The era's baseline is `run-20261215-mergefix-baseline`: fidelity 461 clean, 36 divergent, 2 outcome mismatches, and one game (seed 20261168) that ends before its fork turn. It reproduced 500 of 500 on a second pass.

| Tip | What | Scope | Forkcheck | PASS | ADR |
|---|---|---|---|---|---|
| **`08a27b571b` ← THE PIN** | The upstream merge `7f4ab0967f` (309 commits, six conflicts) and seven commits on it: three crash guards for a mode whose target is gone (`e654441e91` `PutCounterAll`; `e63e874d8f` `PutCounter` and the hidden-zone `ChangeZone`), the copier's departed-player test and its command-zone null check (`f509425b14`, `08a27b571b`), the census wrapper's reveal before a served discard (`1f0f61185f`), and the forkcheck's opt-in diagnostics (`0bc07d4b4f`, `57a63a6135`). Reviewed twice (`docs/ops/*merge-20261215-review-2026-12-15.md`). **A dataset boundary** | everything | `run-20261215-mergefinal-baseline` 500/500 vs the era's baseline, mainline and copy hashes (fidelity 461/36/2); the unfixed merge crashed 6 of 500 (`run-20261215-merge-baseline`); 5 of 500 match the old pin's `run-20261213-optid-a56adb3c27`. Served smoke `m1215revpin` / `m1215finalnew`, 200 games each on its own card scripts: no crash | 12-15 | [ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md) |

## Era 3 — engine `2d8fef80a0` (upstream 11-18, [ADR-0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md))

| Tip | What | Scope | Forkcheck | PASS | ADR |
|---|---|---|---|---|---|
| `a56adb3c27` (the pin to 12-15) | `search-option-identity`, one commit on `2d10c8b369`: the lookahead search names an option by host card id, ability key (unchained for a modal ability the heuristic left chained), label and ordinal; the natural pick is placed by reference and never guessed; rows carry `e`, `ak`, `oi`, `act_e/k`, `nat_e/k/o`, `scan_mis` and per-roll void reasons. Reviewed four times (`docs/ops/*optid*-2026-12-13.md`). **A boundary for lookahead figures**; not for any game without `-search` | search; one field store and one map lookup on each bridged priority ask | `run-20261213-optid-a56adb3c27` 500/500 vs `run-20261210-fb-pair` (fidelity 467/33/0); bridged obs-diff gate `optid-jgate2-20261213` 32/32 games, 32,272 windows (`scripts/jar_identity_gate.sh`, one worker, `iter-405` no carry); searched smoke `optidsmoke` 80 games: every applied act plays the indexed card (88 of 88), 7,656 of 7,656 options agree with the decision record; tape replay 18 of 20 identical, 2 same game | 12-13 | [record](m13-running-record.md), 12-13 |
| `2d10c8b369` | `fb-pair-outcomes`, six commits on `24598437de`: the `-forcebranch` labels row carries each roll's outcome on both branches (`o_act`, `o_hold`); a pair mode behind `-Danvil.forcepair=true`; a finished copy's option-cache entry is dropped (`AnvilOptions.forget`) and `AiCache` is cleared after each copy, both fixes for workers out of heap. **A boundary for `-forcebranch` runs (two crash fixes on that path; not exempt there); not a boundary for any other game** | `-forcebranch` only | `run-20261210-fb-pair` 500/500 vs the era's baseline and vs `run-20261210-box-pin` (the old pin's jar, same evening); fidelity 467/33/0; `forkcheck` plays no `-forcebranch` game | 12-10 21:33 | [record](m13-running-record.md), 12-10 21:34 |
| `cf78d3f046` | Build 1's fixes (`87d9411e7b` and a test commit): the copier gives a copy its own floating mana and its own activating players on effect cards (a copy could refund mana into the live game and ask the live controller); ADR-0131's two departed-player skips; the `SacrificeEffect` index and the charm null check; an unmapped card prints its asking site once. **A boundary for searched games; not exempt** | search-copy / engine (two crash sites) | `run-20261119-b1-fixes2` 500/500 vs the era's baseline (heuristic games cannot see it); fidelity 467/33/0; the fidelity read's searched cells: no leak in 5,379 windows | 11-20 00:15 | [0133](../decisions/ADR-0133-m13-search-copies-leak.md) |
| `68168fb214` | Build 2's guard: a copy-leak check around each Monte Carlo evaluation (`FlatMonteCarloPicker.bracket`, the harness's comparison; `-Danvil.mc.leakcheck=off`). **Not a boundary** | Monte Carlo seats (a check; no game path) | `run-20261120-b2-mcguard` 500/500 vs the era's baseline; fidelity 467/33/0; 96 of 96 Monte Carlo games identical on both jars; no leak in 5,886 comparisons | 11-20 | [0134](../decisions/ADR-0134-m13-build2-one-queue.md) |
| `24598437de` | `audit-stage-a-split`, seven commits: a Monte Carlo rollout's copy never reaches the bridge, so its model seat plays the heuristic; the mode gate's play test leaves the RNG, AI memory and targets alone; every priority option carries `"x"`; a copy's crew and saddle lists map by id and leave out a card that is gone; a copy counts what it leaves out by kind (`copy_skips` in the census). **A boundary for games with a bridged seat against the Monte Carlo opponent; not a boundary for heuristic games** | Monte Carlo rollouts, the copier, the harness's option rows | `run-20261130-pin-a2` 500/500 vs the era's baseline; fidelity 467/33/0; 96 of 96 heuristic-only Monte Carlo games identical on both jars; `iter-405` 0.4980 ± 0.0071 against the Monte Carlo opponent, −1.42 ± 0.55pp paired with the 0.5099 arms | 11-30 | [0138](../decisions/ADR-0138-m13-rollout-seat-isolation-pin.md) |
| `39827cb3b5` | Build 1's inert commit (five commits from `86cedacaf6`): the answer tape (`-tape`) and forced-decision replay (`-b tape:`), the first player in results, `CensusRun -certify` and `PayDirective` deleted, the frame cap under the reader's bound, the search's copy-leak guard | recording / replay | `run-20261119-b1-inert2` 500/500 vs the era's baseline; fidelity 467/33/0 | 11-20 00:15 | [0132](../decisions/ADR-0132-m13-build1-forced-decision-replay.md) |
| `e40ba17c9c` | the Monte Carlo switch on the harness: `-mc on\|max` per heuristic seat (`-mcseats`), profile overrides through a derived profile (`-mcprops`), one row per decision (`-mcdecisions`), the wall guard's extension (`-mcclock`); a decision listener and per-decision counts on the picker's result | harness / AI stats | `run-20261118-mcswitch` 500/500 vs the era's baseline; fidelity 467/33/0 | 11-18 21:20 | [0129](../decisions/ADR-0129-m13-monte-carlo-opponent.md) |
| `26e81c65f1` | three bridge-side fixes on the merged engine: the AI profile draw as a named set (`-profiles`, default the old four), the failed-cast memory on the priority option scan, `AbilityKey.stripRuntime` for a source id before a cost note | harness / serve / recording | `run-20261118-bridgefix-baseline` 500/500 vs the era's baseline; fidelity 467/33/0 | 11-18 18:07 | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) third addendum |
| `09133a7ad4` | three pieces of state a `GameCopier` copy dropped: an effect card's replacement effects and triggers (the commander effect's CR 903.9b replacement), the turn a card entered its zone, the exile links (`ExiledWith`) | copies only | `run-20261118-copier-baseline` 500/500 vs the era's baseline; **fidelity 467/33/0** (from 439/60/1) | 11-18 17:10 | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) addendum |
| `1faef2f33c` | forkcheck: a divergent game's notes name the first game-log entry where the copy and the mainline differ | the instrument | the 61 divergent seeds rerun, 61/61 identical | 11-18 | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) addendum |
| `9074a909c1` | the target surface on a spell copy's new targets: `PlayerControllerAi.preparedCopy` (a no-op hook after upstream's `chooseNewTargetsForCopy`), served by `CensusPlayerController` under the `chooseTargetsFor` name | serve / recording | `run-20261118-copytgt-baseline` 500/500 vs the era's baseline, fidelity 439/60/1 | 11-18 16:28 | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) |
| `1d4048fa2f` | the crash fix inside the boundary: `ComputerUtilAbility.paysOffFor` reads a cast trigger's `ValidCard` as a list (upstream #12809's bug; 19 mainline crashes in 500 unfixed). **The era's baseline: `run-20261118-mergefix-baseline` 439/60/1**, reproduced 500/500 by `run-20261118-mergefix-repeat` | boundary | — | — | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) |
| `9159271002` | a test-only commit: five assertions that pinned heuristic blind spots upstream closed (#12149, #12283) | tests only | — | — | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) |
| `f3d0048edb` | the Monte Carlo count budget, `FLAT_MC_COUNT_BUDGET` (a cherry-pick of `d0e50c61c7` from `../forge-upstream`) | off (a profile property, default false) | `run-20261118-merge-baseline` 424/56/1 + 19 crashes, reproduced 500/500 by `run-20261118-merge-repeat` (the unfixed merge) | — | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) |
| `c3fa2fae0b` | **the merge** onto upstream 11-18 (1,361 commits) — a dataset boundary | boundary | — | — | [0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md) |

Tag `pre-merge-20261118` = era 2's tip `94229a0c8a`. Snapshot jars: `data/runs/merge-20261118/`
(`forge-merge-20261118-copier.jar` serves runs; `-copytgt` is the tip before the copier fixes; `-fix` is the baseline's; the bare name is the unfixed merge).

## Era 2 — engine `97535e047f` (upstream 09-16, [ADR-0110](../decisions/ADR-0110-m12-upstream-merge-20260916.md))

| Tip | What | Scope | Forkcheck | PASS | ADR |
|---|---|---|---|---|---|
| `94229a0c8a` | a test-only commit: `OptionMaskCommandZoneTest` — the option-mask class of the ADR-0122 agreement corpus attributed per shape (King T'Challa's back face from the command zone: the heuristic's phantom cast under the commander tax, upstream forge-ai; Dargo: ADR-0005's late payability; Kozilek's Command offered on X = 0) | tests only | — | — | [0122](../decisions/ADR-0122-union-target-mask.md) addendum 10-05 |
| `5bd040351f` (era 2's pin) | the unfit flag: every targeting node below a Charm node is a mode node (the AI's last chosen mode stays bound as the Charm's sub; Cryptic Command's stale Counter read as unfit while castable) — refs only, no minimum | recording / serve (the option record's `tz`) | `run-20261004-tgtmask3` 499/500, 20260969 the standing seed, fidelity 451/48/1 | 10-05 00:15 | [ADR-0122](../decisions/ADR-0122-union-target-mask.md) addendum |
| `e412dbb24d` | the agreement read's classes: the union walks every Charm node's modes (refs only), X in any cost part (`hasXInAnyCostPart`), the ParentTarget / Targeted text test, stack-zone cards listed; `Obs.targets` marks a label the engine refuses (`ill`) | recording / serve (the option record, the label) | `run-20261004-tgtmask2` 499/500, 20260969 the standing seed, fidelity 451/48/1 | 10-04 22:03 | [ADR-0122](../decisions/ADR-0122-union-target-mask.md) addendum |
| `5b54fbe6ef` | the union target mask: `TargetUnion` lists each priority option's legal-target union on the opts entry (`tg`/`tn`/`tz`; `tg:null`+`tu` where the scan cannot enumerate faithfully), the stack loop beside `getAllCandidates`, targets cleared/restored, scratch RNG; `Obs.decPriority` only; `-Danvil.tgtmask=off` withholds it | recording / serve (the option record) | `run-20261004-tgtmask` 499/500, 20260969 the standing seed, fidelity 451/48/1 | 10-04 20:22 | [ADR-0122](../decisions/ADR-0122-union-target-mask.md) |
| `9c589c1ced` | the option scan runs the realizer's cast-restrictions clause (`CastPlanRealizer.passesRestrictions`: the LKI stack-zone dance + `checkRestrictions`, shared with `legality()`); `Spell.canPlay()` skips the CantBeCast statics, so Spider-Man 2099 was offered on the model's third turn and vetoed (28% of all vetoes); census `optmask/restricted` | serve / recording (the option list) | `run-20261003-castmask` 499/500, 20260969 the standing seed, fidelity 451/48/1 | 10-03 17:29 | running record 10-03 15:50 (item 1 of the 10-02 mask routing; the union mask carries the ADR) |
| `8d82dfa546` | the shuffle mark: every `Player.shuffle` on the store session's game as a `mark` record (either seat; `Obs.ShuffleMarker` on the game's event bus, through `Obs.mark`'s store-session gate); the Ante ledger's cleanse event | recording | `run-20261003-shufflemark` 499/500, 20260969 the standing seed, fidelity 451/48/1 | 10-03 15:35 | [0121](../decisions/ADR-0121-shuffle-mark.md) |
| `cd4b9d9951` | a test-only commit: the CI order-immunity pin in `CardMockTestCase` | tests only | — | — | — |
| `05fea7938d` | certifier merge: `-replay`, the certifier's front over search copies (the pick hook, `replayNatural`, the pay SurfaceDirective's exec record, `trueLine` / `playRng` on runCopy) | recording / replay; off | `run-20260923-certmerge` 499/500, fidelity 451/48/1 | 09-23 12:33 | [0117](../decisions/ADR-0117-certifier-merge.md) |
| `cbe386d2c6` | census: `vr` unconditional, `act_vr` on the mainline's forced ask, `copy:true` on search-copy census rows | recording | `run-20260921-build4-census` 499/500, fidelity 451/48/1 | 09-21 11:53 | [0115](../decisions/ADR-0115-m12-shakedown-scoping.md), [0107](../decisions/ADR-0107-run-launcher-and-checkin.md) addendum |
| `57337a7e38` | void rescue: `-searchvoidrescue` + the `vr` void reason + `Obs.planJson` | search-copy / recording; off in the recipe | `run-20260919-build4-voidrescue` 499/500, fidelity 451/48/1 | 09-19 21:16 | [0114](../decisions/ADR-0114-m12-route-b-rescoped-void-rescue.md) |
| `a37bc6a8b4` | allocation: `-searchalloc` / `-searchfloor` + the `anvil.alloc` ask | off | `run-20260917-build4-alloc` 499/500, fidelity 451/48/1 | 09-17 15:45 | [0112](../decisions/ADR-0112-m12-build4-allocation-head-served.md) |
| `d734937c56` | `-vetofallback heuristic` | serve; off | `run-20260917-build4-vetofb` 499/500 (20260739 flip = the residual, replayed clean) | 09-17 05:45 | [0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md) |
| `7343c40d84` | the ability key on recorded stack entries | recording | `run-20260916-build4-stackak` 499/500 (20260853 flip replayed clean + identical) | 09-16 17:20 | [0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md) |
| `a36975497b` | `-modegate off` (the 09-16 evening's read jar) | serve | `run-20260916-build4-gate` 499/500 | 09-16 16:27 | [0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md) |
| `5dd8ab3ede` | target surface: `PlayerControllerAi.preparedTrigger` + `playTriggerTargets` | serve | `run-20260916-build4-targets` 499/500 | 09-16 15:50 | [0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md) |
| `23b8e36c03` | target surface: the callback hooks | serve | (proved with `5dd8ab3ede`) | — | [0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md) |
| `8137d0c41c` | the flip: views default on + headless console modes | — | `run-20260916-merge-flip` 499/500 vs the merge baseline (views-flag proof 499/500) | 09-16 12:24 | [0110](../decisions/ADR-0110-m12-upstream-merge-20260916.md) |
| `1db054ade4` | the riders | — | — | — | [0110](../decisions/ADR-0110-m12-upstream-merge-20260916.md) |
| `4112a89563` | **the merge** onto upstream 09-16 — a dataset boundary; baseline `run-20260916-merge-baseline` 451/48/1 | boundary | — | — | [0110](../decisions/ADR-0110-m12-upstream-merge-20260916.md) |

Tag `pre-merge-20260916` = era 1's tip `5e333e96930`.

## Era 1 — engine `23c3d2a85d`

Each tip sits on the one below it.

| Tip | What | Scope | Forkcheck | PASS |
|---|---|---|---|---|
| `5e333e96930` | deep: the partial-expansion slot, `-searchdeep` + the deep stage of the acting rule (requires `-searchact`) | search-copy / recording | `run-20260915-build3-deep` 499/500 | 09-15 22:15 |
| `e63a0cac20` | salt: `-searchrollsalt` — the copies' per-roll determinization seed salted, the rate draw unsalted | search-copy | `run-20260915-build3-e5salt` 497/500 (20260739 + 20260853 replay to baseline; 20260853's third replay: three distinct hashes over four runs) | 09-15 18:13 |
| `abec2b2982` | evening 5, mainline surface acting: the two-stage acting rule over the (option, answer) pair, `SurfaceDirective.armMainline` to the seat's next quiescent window, label-guarded, `-searchactkinds`; served trace label = the ability label. On the leaf plumb `de9745d089`: `-searchleaf next\|eot\|h<N>\|end` on the priority slot, the surface slot following, `snap` per roll | search-copy / recording; off | `run-20260914-build3-e5b` 498/500 (20260739 → baseline hash `9e0365815606ddf6`) | 09-15 00:30 |
| `1dd36f7342` | mana-source memo: `ComputerUtilMana.groupSourcesByManaColor` built once per `AnvilOptions` scan | bridged scan | `run-20260914-memo` 499/500; identity gate 32/32 games / 32,306 windows at one worker | 09-14 19:25 |
| `287e8cca45` | Build 3 e4 calibration: the pay slot's leaf family `-searchpayleaf next\|eot\|h<N>\|end` + the per-roll certify-axes `snap` + `-searchclock` | search-copy / recording | `run-20260909-build3-paycal` 499/500 | 09-09 19:54 |
| `15863de0b4a` | e4 probe: `quietProbe` — the payment probe (M9 enumeration + the auto-payability test) RNG- and memory-neutral on every bridged window | bridged path | `run-20260909-build3-e4p` 498/500 (20260744 → baseline hash) | 09-09 16:05 |
| `c26e99824b8` | e4 rescue: the ADR-0102 rescue class behind `-payrescue` | off | `run-20260908-build3-e4r` 499/500 | 09-08 20:55 |
| `e44d83a8327` | e4: the payment surface kind + the copy-side pay gate + the eot leaf + the pay expansion slot + the resolution-effect census row | serve / recording / search-copy | `run-20260908-build3-e4` 499/500 | 09-08 20:15 |
| `41ac60d6b21` | e3: the ordering + damage serve wire, the modern-rule damage enumerator family, the snapshot null guard | serve / recording / search-copy | `run-20260908-build3-e3` 498/500 (20260853 → `6ec06cb75d96f2b2` twice) | 09-08 14:30 |
| `bc01efe1609` | the mode playability gate | serve | `run-20260908-build3-gate` 499/500 | 09-08 11:30 |
| `1e17923c82c` | key fix: `AbilityKey.stripRuntime` | recording | `run-20260908-build3-keyfix` 498/500 (20260744 → `dbf25ab99ce90dee` twice) | 09-08 00:20 |
| `950f318a9e6` | e2: the mode enumerator fix + `Surface.repeat` + the sub-row frame + `mtg.surface.mode` | — | `run-20260907-build3-mode` 498/500 vs the 08-21 seeds (20260853 → `6ec06cb75d96f2b2` twice) | 09-07 20:50 |
| `1ac2ec8dc0b` | Build 3: the served-surface trace fix on `a0ed9e314b5` (= ability keys `b0567608938` + the surface serve wire) | — | 498/500 on `1ac2ec8dc0b` (20260739 → baseline); 497/500 on `a0ed9e314b5` (+ 20260853 → baseline) | 09-07 |
| `b4825285529` | Build 2: the acting rule `103747691cc` → the control arm `1d4b2d817c3` → the loop guard. The day-zero read ran on the `103747691cc` snapshot, the control arms on `b4825285529` | — | 498/500 vs the 08-21 seeds on both `103747691cc` (09-06) and `b4825285529` (09-07); 20260739 → baseline twice each | 09-07 |
| `6eb64b6c538` | Build 3 enumerators | — | 498/500 vs the 08-21 seeds (both misses the residual; 20260739 → baseline twice) | 09-06 s5 |
| `aac9f808bcf` | **Build 0 boundary tip** (ADR-0102; obs sv=3) — a dataset boundary | boundary | 497/500 vs the 08-21 seeds on the final jar (3 misses = the residual); the recording jar's ADR-0025 proof discharged by transitivity | 09-06 |

ADRs for era 1: Build 0 = [ADR-0102](../decisions/ADR-0102-m12-build0-pins.md); Builds 2–3 = the m12 plan's Build order and the
[running record](m12-running-record.md).
