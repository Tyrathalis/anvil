# Decision-surface audit, full pass (2026-12-10): traffic, the open items and three traces

**Doc status:** record · the first of ADR-0139's three pre-charter pieces, made by a side session of the M13 closing session on 2026-12-10. It follows the [12-09 audit](decision-surface-audit-2026-12-09.md) and closes registry items `O-001` to `O-004`. It is reading and counting: no code, fork file or data file was changed, and no game was generated.

Every figure is marked **measured** (counted in this session from files on disk), **read** (taken from code or a document) or **not verified**. A rate is per seat-game: one model seat in one game. A self-play game holds two seat-games.

## Verdict

**The v2 charter can be written from this pass.** The heuristic's share of the model seat is smaller in real choices than the 12-09 audit's list suggests, and larger in silent machinery.

- **The model already answers almost every window that offers a real choice among listed options.** Of about 563 recorded callbacks a seat-game, 308 are answered by the model (measured). Most heuristic-answered callbacks are one-option asks, probes made while the option mask is built, wrappers or notifications.
- **Three heuristic decisions carry real traffic.** They are the payment (about 49 payments of a spell, ability or effect a seat-game, with about 36 mana sources tapped by the auto-payer), the optional-cost variant offered in the mask (asked 13.9 times a seat-game in 22% of games), and the colour of any-colour mana (4.9 a seat-game on the pool, 9.8 on precons).
- **Everything else the heuristic decides is under 2.5 a seat-game each,** and most of it is under 0.5: the optional confirms, scry and surveil, the unless-cost payments, type and name picks, keyword-cost counts, and the cost picks that have no callback (about 0.5 casts a seat-game, a text estimate).
- **Four things the audit of 12-09 called heuristic overrides are not on the served path, or are rarer than feared.** The heuristic's play test does not veto the model's priority pick. The attack repair is engine code and adds an attacker in 0.02% of declarations. Mana abilities are offered to the model at priority. The mode gate is on, and it replaced the model's answer in 18% of bridged mode windows.
- **Two findings change what the equivalence pilot copies.** `cand_abil_proj` is zero in every checkpoint of the lineage because the trainer never loaded the ability table. Every model in M13 was generated with the mode gate on.
- **Held-out precons do not change the picture.** The same callbacks carry the traffic; no callback above 0.25 a seat-game appears on precons alone.

## What was counted

**The census is one JSON line for each controller callback of a seat** ([`Census.java`](../../../forge/forge-ai/src/main/java/forge/ai/anvil/Census.java), read). A wrapped callback writes an entry row. A bridged answer writes a second row with `"by":"bridge"`. A row on a search copy carries `"copy":true`. The count below takes the rows without `copy`, and a seat is a model seat when any of its rows was answered over the bridge.

| Sample | Runs | Games | Model seat-games | Decks |
|---|---|---|---|---|
| Search off, A | 89 self-play iterations of `m13-nosearch` (even positions of the 178) | 21,360 | 42,720 | pool |
| Search off, B | the other 89 | 21,359 | 42,718 | pool |
| Second control | 65 self-play iterations of `m13-control2`, mainline rows only | 15,599 | 31,198 | pool |
| Big run | every sixth self-play iteration of `big-run`, mainline rows only | 20,640 | 41,280 | pool |
| Pool read | `promo-ns-avg5arm-s0` and `-s1`, against the heuristic | 4,999 | 4,999 | pool |
| Precon read | `promo-ns-avg5-pcarm-s0` and `-s1`, against the heuristic | 5,000 | 5,000 | held-out precons |
| Precon read, `iter-405` | `promo-i405pin-pcarm-s0` and `-s1` | 5,000 | 5,000 | held-out precons |

All counts are measured. The files were streamed line by line. The arms' heuristic-opponent and Monte Carlo halves (`h0`, `h1`, `m0`, `m1`) were not counted; the two reads stand in for model-against-heuristic play. A census of held-out precon games exists on disk, in the `promo-*-pcarm-*` reads, so none was generated.

**The count is stable.** Samples A and B are disjoint and agree within 1% on every callback above 1 a seat-game except two with heavy tails, named in the table. The second control and the big run agree with them on the mainline. The scripts and their outputs are in the sessions' shared notes folder under `decision-audit-full/`; they are not in the repository.

**The trajectory stores were read for what the census cannot show.** Two disjoint samples of 30 `m13-nosearch` self-play stores each, 7,200 and 7,199 games, were decoded one game frame at a time (measured).

## Traffic

Rates are asks per model seat-game. "A / B" are the two search-off samples. "SD" is the spread across seat-games, and "games" the share of seat-games with at least one ask. All figures are measured.

### What the model answers

| Callback | A / B | SD | Games | Pool read | Precon read | Note |
|---|---|---|---|---|---|---|
| Priority (`chooseSpellAbilityToPlay`) | 271.4 / 273.5 | 113 | 1.00 | 282.1 | 269.2 | 28.9% of asks offer nothing but pass (43.6% on precons). 88.9% of answers are pass. 29.2 casts a seat-game. |
| Attack declaration | 5.05 / 5.09 | 3.2 | 0.90 | 5.60 | 5.27 | Repair added an attacker in 0.02% of declarations; an assignment was dropped in 0.5% (1.6% on precons). |
| Block declaration | 1.61 / 1.61 | 1.9 | 0.61 | 1.26 | 1.94 | A block was dropped in 4.4% (10.7% on precons); the heuristic took the whole window in 0.009%. |
| Mulligan keep, and tuck | 1.21, 0.21 | 0.5 | 1.00 | 1.20, 0.20 | 1.17, 0.17 | |
| Optional trigger (`confirmTrigger`) | 1.10 / 1.10 | 2.6 | 0.33 | 1.20 | 2.05 | The model answered yes in all but 0.03% of asks. |
| Trigger targets (`playTriggerTargets`) | 2.00 / 2.02 | 2.6 | 0.64 | 2.23 | 1.89 | Every ask is bridged. |
| Copy targets (`chooseTargetsFor`) | 0.56 / 0.59 | 18.6 | 0.02 | 0.31 | 0.04 | Heavy tail: 2% of games hold all of it. |
| Library or zone pick (`chooseSingleCardForZoneChange`) | 3.47 / 3.51 | 3.9 | 0.88 | 3.94 | 2.01 | 91% bridged; the rest list one card or none. 72.5% are optional and offer no decline. |
| Set picks (effect, discard, sacrifice, hand size, entities) | 1.48 / 1.49 | n/a | n/a | 1.51 | 1.61 | 85% bridged; the rest are forced. Five callbacks, summed. |
| Single entity (`chooseSingleEntityForEffect`) | 2.33 / 2.39 | 4.4 | 0.63 | 3.39 | 4.51 | 87% list one option; every other ask is bridged. |
| Trigger order (`orderSimultaneousSa`) | 10.57 / 10.64 | 20.9 | 0.97 | 11.44 | 12.04 | 88% hold one trigger; the rest are bridged. |
| Zone order (`orderMoveToZoneList`) | 1.24 / 1.27 | 2.2 | 0.54 | 1.46 | 1.46 | 99% bridged; 1.4% hold more than 12 cards and go to the heuristic. |
| Mode (`chooseModeForAbility`) | 0.66 / 0.68 | 1.5 | 0.33 | 1.11 | 1.24 | 0.48 bridged. The gate replaced the model's answer in 18.2% of bridged asks (14.0% on the pool read, 6.9% on precons). |
| Combat damage (`assignCombatDamage`) | 2.33 / 2.33 | 3.1 | 0.67 | 2.10 | 3.42 | 7% bridged: the asks with two or more recipients. |
| Yes or no, number, spell pick | 0.10, 0.08, 0.10 | <1 | <0.1 | 0.12, 0.09, 0.09 | 0.30, 0.05, 0.11 | `chooseBinary`, `chooseNumber`, `chooseSingleSpellForEffect`. |

The served tags are read from a store's answer header: priority, attack, block, both mulligan tags, trigger, binary, number, and the six surfaces `entity_one`, `entity_set`, `mode`, `order`, `damage` and `target`. Scry, name and payment are not served.

### What the heuristic answers, with traffic and a v2 disposition

"Reuse" means the option scorer's existing list-of-candidates form fits. "New" means the fork must enumerate candidates that it does not enumerate today. "Handover" means a candidate for the written handover list.

| Callback | A / B | Games | Precon read | What is real in it | v2 |
|---|---|---|---|---|---|
| `payManaCost` | 87.2 / 88.3 | 1.00 | 101.4 | 44.7% are a mana ability's own cost, 38.0 a seat-game: 2.4 picked by the model at priority and about 36 tapped by the auto-payer. 20.9% are effect payments, 18.3. About 49 are payments of a spell, ability or effect. The census does not record the amount, so a zero cost cannot be told from a paid one. | Handover for composition, as the sketch has it. The 2.4 direct mana-ability picks are already the model's. |
| `chooseSingleStaticAbility` | 31.8 / 29.8 | 0.27 | 16.7 | 90% list one option (98% on precons). Most asks are payability probes during mask building. At most 5.3 a seat-game fall inside a payment, and at most 0.58 of those list two or more. Heavy tail: SD 197. | Skip the one-option ask in the fork. Reuse for the rest. |
| `chooseOptionalCosts` | 13.9 / 13.9 | 0.22 | 5.3 | Every ask offers one optional cost: a yes or no on kicker, buyback and the like. It is asked while the mask is built, once for each such ability at each window. 0.26 casts a seat-game carried an optional cost. | New: one mask option for each variant, which removes the callback. |
| `chooseCardsForConvokeOrImprovise` | 9.0 / 8.5 | 0.08 | 2.3 | Mostly probes. At most 1.47 a seat-game fall inside a payment. | Handover with payment composition. |
| `chooseCardsToDelve` | 6.9 / 7.0 | 0.13 | 1.1 | Mostly probes; 45% ask for zero cards. At most 0.91 a seat-game fall inside a payment. | Handover with payment composition. |
| `chooseColor` | 4.92 / 5.02 | 0.63 | 9.82 | 99.8% are "Select Mana to Produce": the colour of any-colour mana during a payment. | Handover with payment composition. The 0.01 other asks reuse. |
| `chooseSingleReplacementEffect` | 4.39 / 4.40 | 0.94 | 4.03 | 98.7% list one option. 0.06 a seat-game are a real choice. | Skip the one-option ask. Reuse. |
| `confirmAction` | 2.36 / 2.41 | 0.73 | 1.49 | A real yes or no each time. About half is the commander's return to the command zone; 0.53 is "copy the spell". Heavy tail: SD 18.6. | Reuse (yes or no). |
| `chooseCounterType` | 2.14 / 2.16 | 0.60 | 3.24 | Every ask lists one type, on the pool and on precons. | Skip in the fork; no surface needed at this pool. |
| `payCostToPreventEffect` | 1.66 / 1.67 | 0.68 | 0.47 | Pay an unless-cost or not. | Reuse (yes or no). |
| Mandatory `playTrigger`, `playSpellAbilityNoStack` | 0.92, 16.6 | 0.31, 0.99 | 0.81, 19.4 | Wrappers. The targets of a stack trigger reach the model through `playTriggerTargets`. What `doTrigger` decides inside `playSpellAbilityNoStack` is not counted by the census. | See open item 12. |
| `chooseStartingPlayer` | 0.50 | 0.50 | 0.50 | Forced: the seat plays first. | Reuse (two options). |
| `arrangeForSurveil`, `arrangeForScry` | 0.48, 0.25 | 0.35, 0.17 | 0.08, 0.51 | 95.6% of surveils look at one card, 72.7% of scries at two. | Reuse: the scry surface exists in the fork and is not served. |
| `confirmReplacementEffect` | 0.41 / 0.42 | 0.24 | 0.16 | Yes or no. | Reuse. |
| `chooseManaFromPool` | 0.38 / 0.69 | 0.04 | 6.48 | Which floating mana to spend. Heavy tail on precons: SD 96, and the `iter-405` precon read gives 2.34. | Handover with payment composition. |
| `chooseSomeType` | 0.18 / 0.17 | 0.05 | 0.12 | 80% list two or more types. | Reuse: options are recorded in the stores already. |
| `chooseProtectionType`, `chooseColors` | 0.13, 0.11 | 0.06, 0.07 | 0.01, 0.07 | Five or six colours; one colour. | Reuse. |
| `chooseNumberForKeywordCost` | 0.105 / 0.108 | 0.10 | 0.105 | 79% have no upper bound below 25: multikicker, replicate and the like. | New: a number in the cast plan. |
| `chooseCardName` | 0.053 / 0.053 | 0.05 | 0.012 | A name from the card database. | Handover, as the sketch has it. |
| `getAbilityToPlay`, `playSaFromPlayEffect` | 0.051, 0.051 | 0.04 | 0.19, 0.19 | 99% of the first list one ability. The second is a real play-or-not on a free cast. | Reuse (yes or no). |
| `chooseSingleCardFace` | 0.046 / 0.050 | 0.04 | 0.012 | 31% list three faces. | Reuse. |
| `chooseSpellAbilitiesForEffect` | 0.040 / 0.035 | 0.01 | 0.088 | One of two or three. | Reuse. |
| `chooseCardsPile`, `chooseKeywordForPump`, `vote`, opening-hand actions | 0.024, 0.017, 0.013, 0.013 | ≤0.02 | 0.016, 0.000, 0.025, 0.001 | The pump keyword is random. Opening-hand asks list one card. | Reuse; the opening-hand ask is a yes or no. |
| `specifyManaCombo`, `chooseColorAllowColorless`, `chooseTarget`, `exertAttackers`, `chooseCardsToRevealFromHand`, `chooseCardsToDiscardUnlessType`, `chooseCardsForSplice` | each ≤0.006 | <0.01 | `specifyManaCombo` 0.050 | | Reuse, or handover with payment for the mana split. |
| Seen on precons only: `payCombatCost`, `chooseFlipResult`, `announceRequirements`, `willPutCardOnTop`, `confirmStaticApplication`, `chooseSector`, `enlistAttackers`, `chooseCardsForEffectMultiple` | 0 | 0 | 0.22, 0.023, 0.016, 0.011, 0.004, 0.001, 0.001, 0.001 | The attack tax is the only one above 0.03. | Fold the tax into the attack decision. The rest reuse or hand over. |

**No row was written in any sample** for the dice callbacks, `chooseSprocket`, `divideShield`, the assist pair, `confirmBidAction`, `orderBlocker`, `chooseSingleCardState`, `sideboard`, `chooseStartingHand` or `chooseCardsYouWonToAddToDeck` (measured: absent from 247,000 seat-games). They are handover candidates at zero traffic.

**Non-decisions with traffic:** `playChosenSpellAbility` 29.2, `autoPassCancel` 20.5, `orderAndPlaySimultaneousSa` 10.6, `notifyOfValue` 5.0, `reveal` 1.9, the two start-of-game reveals 1.0 each, `awaitNextInput` 0.5.

### What the census cannot count

- **Cost picks with no callback** (`AiCostDecision`). A text match on the stored cast strings finds 0.74 casts a seat-game whose non-mana cost names a choice, of 29.2 (measured on 7,200 games; the match is a regular expression and is an estimate). About 0.22 of those are "remove a counter from" the source itself, which is no choice. The largest real ones are crew (about 0.10), "sacrifice another creature" or a land (about 0.15) and "discard a card" (0.03). The estimate does not see costs of triggers and effects.
- **The two overloads that bypass the census** (`chooseNumber` and `chooseBinary` with parameters) and the three sticker callbacks. Not counted anywhere.
- **Alternative costs.** 0.50 casts a seat-game used one (evoke 33%, flashback 25%, bestow 17%, escape 11%; measured). How often an alternative was hidden because the base cost was payable is not counted.
- **Asks made on search copies.** The searched arms' copies add their own rows; only the mainline is in the tables.

### Precons against the pool

The precon read differs from the pool read in degree and not in kind (measured, 5,000 seat-games each). Priority asks with nothing but pass rise from 26.6% to 43.6%. Re-asks after a failed cast rise from 0.87 to 3.02 a seat-game. Colour picks for mana double, and floating-mana picks rise from 1.1 to 6.5 with a heavy tail. Optional-cost, delve and convoke asks fall by half or more. Attack-tax payments appear at 0.22. The mode gate has less to gate: 78.6% of bridged mode asks had no heuristic-playable mode set, so the model answered freely.

## How often each input cut binds

Measured on the two store samples unless marked.

| Cut | Binds | Basis |
|---|---|---|
| History, 8 records | At 99.7% of bridged windows. | The window is the last 8 controller records of either seat, not the last 8 actions. At a priority window 54.7% of the slots hold priority records, 13.9% payment entries, 4.4% `autoPassCancel`, 3.7% `chooseSingleStaticAbility` probes and 2.5% optional-cost asks. The seat's own records fill a median of 4 of the 8. |
| Stack, 8 entries | At 0.14% of bridged windows (0.15% and 0.13% in the two samples). | 74% of bridged windows have an empty stack and 21.6% one entry. |
| Targets, 4 slots | Never on a cast or a trigger: no cast in 420,000 had more than 3 targets, and 0.09% had 2 or more. On the tuck, 0.16% of tucks return more than 4 cards. | Cast answers and tuck answers in the stores. |
| Sets, 12 answer slots | 0.23% of hand-size discards ask for more than 12 (0.33% on precons). 1.4% of zone orderings, 0.08% of trigger orderings and 0.01% of damage assignments hold more than 12 items and are never asked. | Census and stores. A candidate list longer than 12 is not a cut: 21.5% of library picks list more than 12 cards and are served. |
| Combat count, 12 | 0.31% of attack declarations assign more than 12 attackers (0.93% on precons). | Census, the `assign` field. |
| Number classes, 18 | 1.8% of bridged number windows have a maximum above 17, at 0.08 windows a seat-game. | Store `chooseNumber` arguments. For X in a cast the legal maximum is not recorded; 0.19% of 0.37 X casts a seat-game chose 16, the highest value seen. |
| Payment sets, 8 | Not measured. | The payment tag is not served, so no M13 store holds a payment window with a plan. |

The history cut is the only one that binds often, and it binds by design. Its content is the finding: more than half of the model's history is its own passes and the auto-payer's bookkeeping.

## The 12 open items of the 12-09 audit

Items 3, 4 and 6 to 12 and the two rechecked claims were read in the fork at `2d10c8b369` by a subagent of this session, whose report is appendix A; items 1, 2 and 5 by the session. "Read" means the code says so at the lines given; "inferred" means it follows from the code and was not run. Paths are in `../forge`: PCA is `PlayerControllerAnvil.java`, PCAi `PlayerControllerAi.java`, CU `ComputerUtil.java`, CUM `ComputerUtilMana.java`, CPR `CastPlanRealizer.java`, Surf `Surfaces.java`, Opt `AnvilOptions.java`.

| # | Item | Status | Finding |
|---|---|---|---|
| 1 | Whether generation passes `-modegate off` | **Settled: it does not.** | The trace of `O-004` above (measured). |
| 2 | Which surface tasks the production checkpoint serves | **Settled.** | `iter-405`'s config lists `surf_one`, `surf_set`, `surf_mode`, `surf_order`, `surf_damage` and `surf_target`, and a store's answer header lists the matching six surface tags (measured). Scry, name and payment are not served, so those rows of the 12-09 table are heuristic on the mainline. |
| 3 | Whether mana abilities appear as priority options | **Settled: they do.** | No filter on the mask drops them (Opt:302-342, read). The model picked one in 2.4 casts a seat-game, 8.3% of its casts (measured in the stores). The priority record labels them `ability`, so only the ability key tells them apart. |
| 4 | Who sets targets for the modes of a modal spell the model casts | **Settled in code; the size is measured in part.** | The model's cast plan never carries mode targets (CPR:75-98, read). When the heuristic picks the modes it picks their targets with them (`CharmAi`, read). When the model's mode answer stands, no step on the AI cast path sets targets: `chooseTargetsFor` has no caller there (read), so the target surface is never asked and a mode that needs a target is aborted at the stack (inferred). The worker logs agree: 2,410 modal spells were refused with "failed to target" in sample A, 0.056 a seat-game against about 0.44 modal casts (measured). The 12-09 audit's "probably heuristic" is wrong for the case where the model picks the modes. |
| 5 | Whether the payability mask calls `canPayCost` | **Settled 12-09: it does not.** | The 50% coin flip inside `canPayCost` is gated on a planeswalker ability (CUC:605-613, read), so it does not fire on the attack-tax check either (inferred). |
| 6 | Whether the heuristic's card memory is written for the model seat | **Settled: yes, and mostly outside any snapshot.** | The mask's payability scan runs the auto-payer in test mode with no memory snapshot; it clears and writes the tap, sacrifice and unpaid-cost sets and clears three reservation sets on every scan (CUM:636-639, 820, 887-890, 1526-1545, read). Reservations are written by the heuristic bodies the seat still runs: `doTrigger`, `CharmAi`, `canPlayFromEffectAI` (read; which cards fire them is inferred). Only the payment probe and the mode-gate probe restore the memory. A reservation can make the mask call an option unpayable for the rest of the turn (inferred). Its rate is not measured: a counter on the writes would settle it. |
| 7 | The companion choice | **Settled.** | `Match.java:351-355` calls `assignCompanion` whenever a deck has a sideboard, with no format check, and it asks through `chooseSingleEntityForEffect` (`Player.java:3292`, read). The entity surface can answer it. Whether any pool deck carries a companion was not checked; no such ask can be told apart in the census. |
| 8 | `announceRequirements` on the model's cast | **Settled: the AI cast path never calls it.** | Its callers are the human path and two effects (read); the census shows it only on precons, 0.016 a seat-game (measured). X in a mana cost comes from the cast plan (CPR:171-195, read). X in a non-mana cost is left unset on a model cast, so such an ability is cast with X of 0 (inferred). `Announce$ NumTimes` is set by the auto-payer, on probes too (CUM:1756-1766, read). |
| 9 | The 999-action guard against the re-ask loop | **Settled: re-asks cannot reach it.** | All re-asks run inside one callback and add at most one to the counter (PCA:654-795, read). A pick that is realized and then fails in the engine does count, which is what the failed-cast mask is for. When the guard trips, priority passes with a log line and no cap reason (`PhaseHandler.java:1255-1258`, read). |
| 10 | `DrawAi:132` | **Settled: a probe, with side effects.** | It never pays. For a "Hand" or "Random" discard it calls the controller's `orderMoveToZoneList`, which is a bridged order window, and "Random" draws from the game's random stream (read). It is reached only from heuristic play tests (inferred). |
| 11 | The method counts | **Settled by script.** | `PlayerController` declares 112 abstract methods. The census wrapper overrides 109 of them and 2 hooks; it does not wrap the three sticker methods. PCA overrides 12, not 13. The heuristic controller answers two more unwrapped questions the audit did not list: `acceptsDrawOffer` and `sideboardsByItself`. The wrapper's header still says 109 abstract methods. |
| 12 | Which target choices reach the target surface | **Settled.** | Stack triggers, mandatory and accepted optional triggers, and copies that may choose new targets reach it, after the heuristic's own preparation succeeds (read). Targets chosen inside `playSpellAbilityNoStack` and `playSaFromPlayEffect` do not: the heuristic's `doTrigger` or `canPlayFromEffectAI` sets them with no hook (PCAi:772-776, 1607-1632, read). Those wrappers fire 16.6 and 0.05 times a seat-game (measured); how many of the first carry a target choice is not counted. A divided target is never offered (Surf:955-959, read). |

**Two claims of the 12-09 audit, rechecked.**

- **"A server decline returns a random echo" is partly wrong.** A declined set, mode or target window returns the first `min` options, or nothing when the minimum is 0; it is not random (`GrpcBridge.java:228-240`, read). A declined single pick, tuck, yes or no and number are random. A declined order or damage window falls to the heuristic, a declined priority window passes, and a declined attack or block is empty. Every single-pick, tuck, yes-or-no and number round trip draws from the game's random stream whether or not the echo is used (`EchoDraw.java:8-13`, read).
- **"A single pick cannot be declined" is confirmed** (Surf:243-257, 767-836, read). The one decline offered anywhere is an optional re-target, and a set window whose minimum is 0 can answer empty.

## What the 12-09 audit did not cover

A second subagent surveyed the six areas the 12-09 audit named as not covered. Its report, with every line reference, is appendix B. The findings that bear on v2:

- **The per-effect AI classes (153 files).** On the served mainline none of them vetoes the model's priority pick. The cast-plan realizer checks legality and payability only (CPR:258-275, read). The heuristic's play test runs on the pick only under `-vetofallback heuristic`, which the recipe does not set, and in `selectOnePick`, which runs only when the server does not advertise one-shot casts; the model server does (read). **The 12-09 audit's Class 4 row "veto or failure of a pick" is wrong for the served path.** The classes reach the seat five other ways: trigger and effect preparation (`doTrigger`, overridden in 114 classes), the unbridged choosers, the yes-or-no confirms (`confirmAction`, 51 classes), the mode gate, and the optional-cost pre-filter.
- **Per-card AI hints.** Card scripts hold 362 distinct `AILogic` values in 2,057 uses (read by grep). None removes a spell from the model's mask. They act on the seat through the optional-cost variant, the mode gate, payment composition (`AIManaPref`, `AIPhyrexianPayment`, `AILifeThreshold`, `AIXMax`) and every heuristic chooser. `AI:RemoveDeck` acts on the seat only in two random-pool effects and in heuristic choosers whose surface is unserved.
- **The auto-payer.** It is greedy and pays one mana symbol at a time: floating mana first, then the symbol with the fewest sources. Sources are ordered by a score that spares cards with other abilities and cards that can attack or block. It skips sources whose tap would defeat the spell, sources reserved for a combo, and sacrifice sources it judges not worth it. It pays 2 life for a Phyrexian symbol when no source is left and life is above 2 (CUM:627-925, read). One random draw is on the path: the main-phase-2 reservation check draws from the game's random stream although its property is 100 in all six profiles, so the outcome is fixed (CUM:1537-1539, read).
- **Attack and block.** On a bridged window the heuristic's attack controller decides nothing. **The 12-09 audit's "tier-2 wholesale heuristic attack" is wrong:** the repair is the engine's `AttackConstraints` (read). The heuristic silently removes attackers whose attack tax it cannot pay, and those removals are not in the census's `dropped` count (read). The block controller decides a window only when repair fails, 0.009% of block windows (measured). Exert, enlist, the attack tax, blocker order and damage amounts stay heuristic.
- **Multiplayer-only paths.** Assist, "choose an opponent", the gift recipient, the attack's defender and votes are forced or one-option with one opponent. Each becomes a real choice in a four-player track. Monarch, initiative and goad choosers were not located.
- **Engine shortcuts for AI seats.** The 12-09 audit's Class 3 rows are all confirmed and a grep finds no further behavioural site in `forge-game` (read). Two differences are not keyed on the AI flag: the AI seat casts through its own code path (`ComputerUtil.handlePlayingSpellAbility`), which carries the failed-cast memory, and its full-control flags are empty.

## The three traces

### `O-003`: `cand_abil_proj` is zero because the trainer never loaded the ability table

**Settled.** The projection's output is multiplied by a mask that is true only where a candidate has an ability-table row ([`model.py`](../../anvil/policy/model.py), `_cand_abil`; read). The training dataset fills that row only when it was built with an ability table ([`dataset.py`](../../anvil/training/dataset.py), `ak_of_cand`; read). `anvil.training.rl` had no code to load a table until commit `fcf9df7` of 11-27, and since `5fe2689` of 11-30 it loads one only under `--train-abilities`, which is off by default and which no M13 arm set (read from git and `scripts/m13_arms.sh`). So every candidate's row was −1 in training, the mask was zero, and the gradient of both weight and bias was exactly zero. Weight decay leaves a zero weight at zero.

- **Measured:** the weight and bias are exactly zero (163,840 of 163,840 entries) in `big-run/iter-000`, `big-run/iter-405`, `m13-control2/iter-064`, `m13-nosearch/avg-169-173` and the served surface build `m12-build4-e1a-tgt`.
- **Measured:** `m13-control2`'s trainer logged the projection's gradient norm in 1,063 rows across 65 iterations, and every row reads 0.0.
- **Read:** the servers were given the table (`--server-args '--abilities …'`), so at serve time the candidates had rows and the zero weight returned zero.
- **The same cause reaches two more inputs.** With no table in the trainer, the stack entries' ability rows and the surface windows' ability rows were also −1 in training while the servers supplied them. The [11-27 audit](../design/anvil-audit-2026-11-27.md) found this, and the canonical register's entry 10 carries its cause; ADR-0139 listed the trace as not done. This trace confirms the 11-27 reading with the gradient rows.
- **Not traced:** why the Build 4 re-warm, which names `cand_abil_proj` as a path to train and loads the table in `search_distill.py`, also left it at zero in `m12-build4-e1a-tgt`.

**For the equivalence pilot:** `iter-405` never read an ability's text at the pointer, at a stack entry or at a surface window during reinforcement learning. A v2 scorer that reads ability text is given an input its target never used. The pilot's pass line has to allow for that, or the pilot's network is fed the same −1 rows.

### `O-004`: M13's generation ran with the mode gate on

**Settled.** `-modegate` appears in none of 3,085 `run.json` files and none of 296,329 worker `cmd.txt` files under the generation runs of `m13-nosearch`, `m13-control`, `m13-control2` and `big-run` (measured). The gate defaults on and only `-modegate off` lifts it ([`AnvilRun.java:502`](../../../forge/forge-gui-desktop/src/main/java/forge/view/AnvilRun.java), read). The store manifests do not record forge arguments, so the runs' manifests are the evidence. The census confirms it from the other side: every bridged mode row carries a `gate` value of `pass`, `defer` or `free`, and none carries `off` (measured).

**What the gate did** (measured, search-off samples, 0.48 bridged mode asks a seat-game): the model's answer stood because it was inside the heuristic's playable set in 51.4%; the model answered freely because the heuristic could not fill the minimum in 30.4%; and the heuristic's answer replaced the model's in 18.2%, which is 0.087 windows a seat-game. The 12-09 audit's doubt was right, and Neon's reading of 12-10 is confirmed. The ledger's claim that the served recipe carries `-modegate off` is wrong for every M13 run.

### Events between decision windows: the stores hold none

**Settled; Neon's statement is confirmed.** A game frame holds six kinds of record (measured on 14,399 games): one `game` header, one `end`, `dec` records (1,126 a game), their `ret` answers (998), `ans` lines (588) and `mark` records (7.3). Every `mark` is a library shuffle. There is no record of a draw, a zone move, a life change, damage, a resolution or a phase change.

Three things in the stores are near to events, and v2's event record should know of them.

- **Every wrapped callback is stored, the heuristic's included, with its answer.** The stores hold the heuristic's answer to `chooseOptionalCosts`, `chooseColor`, `chooseCardsToDelve`, `confirmAction` and the rest (measured: an answer is joined to every such record). They hold the option list only for scry, surveil and type picks. A supervised first rung that matches the heuristic on the new surfaces therefore has labels on disk and lacks candidates.
- **Notification callbacks are stored** (`notifyOfValue` 4.9 and `reveal` 1.9 a seat-game), each with a full observation.
- **Each `dec` carries a full state snapshot,** so a difference of consecutive snapshots recovers the net change between two records, without its order or cause, and only as often as a callback fires.

## What the charter must decide

1. **The handover list's first entries.** The traffic supports the sketch's two, payment composition and card naming, and adds their cousins by name: delve and convoke picks, the colour of produced mana, floating-mana choice and the mana split. Together they are the payment and they are about 60% of the heuristic's real traffic.
2. **Whether the optional-cost variant becomes a mask option.** It is the largest heuristic choice outside payment and it is made before the model sees its options. One option for each variant removes the callback.
3. **Whether one-option asks are removed in the fork or carried as counted non-decisions.** `chooseSingleStaticAbility`, `chooseSingleReplacementEffect`, `chooseCounterType`, `chooseSingleEntityForEffect` and `orderSimultaneousSa` are 87% to 100% one-option. They also fill the history window.
4. **What a history record is.** At 8 records the window holds passes and bookkeeping. The charter chooses between a longer window, a window over actions only, and the event record.
5. **Whether priority asks with nothing but pass are shown to the model.** They are 28.9% of priority asks on the pool and 43.6% on precons, about 78 and 117 a seat-game. This is the stops question of the sketch with its size attached.
6. **The mode gate.** v2's generation either runs with it off, which needs the model to aim its own modes' targets, or lists it as a handover that is counted. Either way the equivalence pilot's target was trained behind the gate.
7. **Ability text at the pointer.** v2 either reads it, and then the equivalence target never did, or leaves it out and matches `iter-405`'s inputs.
8. **A decline for optional picks.** 72.5% of library picks are optional and the model cannot decline; the optional trigger it can decline it accepts 99.97% of the time.
9. **The census and the stores for v2.** The payment amount, the option list of every heuristic-answered callback, a probe flag on asks made during mask building, and the two bypassing overloads are each missing today and each was needed by this count.
10. **The cuts.** Only history binds often. Stack 8, targets 4 and number 18 bind in under 2% of their windows; sets and combat at 12 bind in under 1.5%. The charter can keep them and write each as a counted truncation.

## What was not settled

- **The traffic of cost picks with no callback.** The 0.5 casts a seat-game is a text estimate on casts only. A census row from `AiCostDecision`, with the cost type and the number of candidates, would settle it.
- **How many `playSpellAbilityNoStack` calls carry a target or an optional choice** made by the heuristic (item 12). The wrapper fires 16.6 times a seat-game and the census records nothing inside it.
- **How often a heuristic memory write changes the model's mask** (item 6). A counter on the writes during mask scans would settle it.
- **The share of modal casts that fail for want of a target** is measured from log lines (0.056 a seat-game) and is not joined to the mode rows, so the share among windows the model answered is not known.
- **Probes against payments.** For the static-ability, delve and convoke asks the count gives an upper bound on asks inside a payment, from row order. A probe flag in the census would settle it.
- **The payment-set cut** and the legal maximum of X in a cast are not recorded anywhere on disk.
- **Why the Build 4 re-warm left `cand_abil_proj` at zero** was not traced.
- **Whether a pool deck carries a companion**, and whether any `forge-ai` branch differs between the pins `24598437de` and `2d10c8b369` beyond the two `-forcebranch` commits, were not checked. The census is of games on `24598437de` and `68168fb214`; the code was read at `2d10c8b369`.
- **The heuristic-opponent and Monte Carlo halves of the arms**, and the copies' rows of the searched arms, were not counted.

---

## Appendix A: the open-items subagent's report, unedited

None of it was rechecked by the session except where the sections above say measured.

Read-only audit of the fork at `2d10c8b369` (clean tree, nothing changed, nothing built or run). Paths are under `/home/tyrathalis/Everything/Projects/forge/`. Abbreviations: PCA = `forge-ai/src/main/java/forge/ai/anvil/PlayerControllerAnvil.java`; Census = `.../anvil/CensusPlayerController.java`; Surf = `.../anvil/Surfaces.java`; Opt = `.../anvil/AnvilOptions.java`; CPR = `.../anvil/CastPlanRealizer.java`; PCAi = `forge-ai/src/main/java/forge/ai/PlayerControllerAi.java`; CU / CUM / CUC = `forge-ai/.../ai/ComputerUtil.java` / `ComputerUtilMana.java` / `ComputerUtilCost.java`; PC = `forge-game/src/main/java/forge/game/player/PlayerController.java`; Grpc = `forge-gui-desktop/src/main/java/forge/anvil/GrpcBridge.java`. Every bullet is tagged (read) or (inferred).

**Three places the audit is wrong:** item 4 (model-chosen modes get no targets from anyone on a cast), claim (i) (the set echo is not random), and item 11's PCA count (12 overrides, not 13). Details below.

### 3. Mana abilities as priority options — SETTLED: they are offered; no filter drops them
- (read) Opt:302-316 builds from `ComputerUtilAbility.getSpellAbilities` → `Card.getAllPossibleAbilities` (`forge-game/.../card/Card.java:7513-7525`), which iterates `getSpellAbilities()`. `CardState.getSpellAbilities` (`CardState.java:467-473`) includes mana abilities; only `getNonManaAbilities` (482-489) removes them.
- (read) The only drops are: unplayable (Card.java:7593-7598), `isLandAbility() || !canPlay()` (Opt:316), `passesRestrictions` (Opt:323), `hasFailedToCast` (Opt:335-339), payability (Opt:342). `getOriginalAndAltCostAbilities` (ComputerUtilAbility.java:104-160) has no mana filter. No `AiPlayDecision` filter runs on the mask.
- (read) The stock AI only de-prioritises them (ComputerUtilAbility.java:489-491, `p -= 9`). The single `isManaAbility` filter in PCA is the forced-pair arm (PCA:552).
- (read) The priority record cannot tell them apart: `Obs.kind` has no mana branch, so they log as `"kind":"ability"` (Obs.java:1202-1205). Only `AbilityKey.kind` says "mana" (AbilityKey.java:274).
- (inferred) A picked mana ability passes CPR legality, pays through CU:149, resolves at once (`MagicStack.java:219-250`), and the mana floats. Each activation is one iteration of the 999 loop (item 9).

### 4. Charm mode targets on a model cast — SETTLED; the audit's "probably heuristic" is wrong when the MODE surface answers
- (read) The model's CastPlan never carries mode targets. A modal option fits only with zero refs, or through the "modal" rung, which discards refs (CPR:75-98). No `canPlaySa` runs on the mainline cast (CPR:17-21, PCA:893).
- (read) Cast path: PCAi:977-984 → `playWithRollback` → CU:83; `CharmEffect.makeChoices` at CU:129 → `chooseModeForAbility` (`CharmEffect.java:287`) → Census:873-885.
- (read) **Modes:** `Surf.forceMode` (1362-1376) → `askMode` (1408-1451). The model's answer stands when MODE is bridged, the window is nontrivial and the answer valid. With `modeGate` on it must also be that every pick passes `canPlaySa`, or that fewer than `min` modes pass (Surf:1427-1445). With the gate off it always stands. Otherwise PCAi:1229-1245 runs: `doTrigger(sa,true)` → `CharmAi.checkApiLogic` (CharmAi.java:26-108).
- (read) **Targets when the heuristic picks modes:** heuristic, jointly with the mode. `chooseOptionsAi` binds targets on each sub through `canPlayWithSubs` (CharmAi.java:118-122); `chainAbilities` clones the subs (CharmEffect.java:311-325).
- (read) **Targets when the model picks modes:** nobody. `forceMode` returns the `possible` subs as they are (Surf:1374-1376). The gate probe restores each sub's previous targets (Surf:1483-1495). CU:129-149 has no targeting step: `chooseTargets` is only the TargetingPlayer deferral (PCAi:1037-1058), computed before modes exist. `chooseTargetsFor` has no caller on this path; its callers are `SpellAbility.java:2161` (`setupTargets`, called only from human `PlaySpellAbility.java:678` and PCAi:1537), `ChooseGenericEffect.java:95`, PCAi:1045 and PCAi:1577. So the TARGET surface is never asked.
- (inferred) A model-chosen mode that needs a target and has none (or a stale one) fails `hasLegalTargeting` at `MagicStack.java:269` → `abortIllegalAddition` (481-494). PCAi:1016-1027 then notes a failed cast and Opt:335 masks it for the turn. Only non-targeting modes cast cleanly.
- (inferred) ADR-0105's addendum ("the cast path re-chooses every target through chooseTargetsFor") describes the human path, not this one. **To confirm:** grep a served run's game log for "Couldn't add to stack, failed to target" on casts whose `chooseModeForAbility` census row has `by=bridge, ok=true`.
- (inferred) When the heuristic finds no playable mode for a spell, `chosenList` stays null and the spell is cast with no modes (CharmAi.java:79-87, CharmEffect.java:299-300).

### 6. AiCardMemory writes for the model seat — SETTLED: yes, and most sit outside any snapshot
Snapshot/restore exists in two places only: `quietProbe` (PCA:1321-1339; callers PCA:1182-1183, 1369-1370, 1477-1478, 1507-1508) and `playableModes` (Surf:1466, 1508). `withScratchRng` (Opt:262-270) guards RNG only.

| Path | Writes | Snapshot? |
|---|---|---|
| Mask scan and realizer payability: Opt:273 → 342 → `payable` (91) → `canPayManaCost` (Opt:150); CPR:87, 106 | clear PAYS_TAP/SAC (CUM:636-639); remember PAYS_TAP (CUM:820); add UNPAID_COSTS (CUM:887-890); `isManaSourceReserved` (CUM:1363) clears HELD_DECLBLK / ENEMY_DECLBLK / CHOSEN_FOG (1526-1529) and HELD_MAIN2 (1545) | **No** (read) |
| Payment probe (enumerate, autoPayable) | same test-mode writes | Yes (read) |
| Real payment: `autoPay` (PCA:1344), CU:149 | same, plus CUM:1225-1230, CUC:295, ManaSacrifice.java:161 | No, real action (read) |
| Mode-gate probe | whatever `canPlaySa` writes | Yes (read) |
| Heuristic bodies the seat runs: `doTrigger` from PCAi:774, 1544, 1580, 1635; CharmAi from PCAi:1242; `canPlayFromEffectAI` PCAi:1626; `canPlaySa` at PCA:802, 849 and CU:112 | reservations via `reserveManaSources` (AiController.java:891-934), called from ComputerUtilCard.java:1628, 1977, FogAi.java:108-110, AttachAi.java:1456, DamageDealAi.java:274; also AnimateAi.java:818-830, CountersPutAi.java:296, ChangeZoneAi.java:2163, AttachAi.java:1472, ChooseTypeAi.java:107, SpecialCardAi.java:678, 734 | No (sites read; which fire for which card is inferred) |
| Reveals to the seat | REVEALED_CARDS (PCAi:583, 590) | No (read) |

- (read) HELD_NEXT_SPELL is cleared only by the heuristic chooser (AiController.java:1892), which the bridged seat never runs. For the model seat it lasts until `resetAtEndOfTurn` (PCAi:1918-1921, called at `PhaseHandler.java:457`).
- (inferred) Reservations written by a trigger's heuristic can make the mask call an option unpayable and steer the auto-payer for the rest of the turn.

### 7. Companion — SETTLED
- (read) `Match.java:351-355`: when the deck has a Sideboard section, `player.assignCompanion(game, person)` runs; `person` is the seat's controller (Match.java:280).
- (read) `Player.java:3225-3299` collects legal companions from the sideboard and calls `chooseSingleEntityForEffect(view, fakeSa, …, true, null)` (3292). That reaches Census:355-372, so ENTITY_ONE can answer with two or more legal companions; otherwise `ChooseCompanionAi` picks at random (ChooseCompanionAi.java, `chooseSingleCard`). `SubgameEffect.java:111` is the second caller.
- (read) Nothing excludes Commander: there is no game-type check at Match.java:351-355, and `DeckFormat.Commander` allows a sideboard of 0-10 (`forge-core/.../DeckFormat.java:80`).
- (inferred) Whether the pool's decks carry a sideboard with a companion is a deck-file question, not checked here.

### 8. announceRequirements and X — SETTLED: the AI cast path never calls it
- (read) Callers are `PlaySpellAbility.java:752, 774` (human), `BidLifeEffect.java:28`, `ChooseNumberEffect.java:72`. PCAi:321-350 answers only the last two.
- (read) Model cast, X in the mana cost: `CPR.tryApply` sets `setXManaCostPaid(ans.x)` only when `readsX` (CPR:171-195). Payment reads it back at CUM:1728, forces 1 if X is 0 and XMin > 0 (CUM:1731-1734), and rewrites it (CUM:1750).
- (read + inferred) X only in a non-mana cost part: `readsX` is false, so the realizer sets nothing and `clear()` nulls it (CPR:228-235). The heuristic's `setMaxXValue` (CUC:748-813) lives in per-API play logic the model cast skips. Inferred: such abilities are cast with X = 0.
- (read) `Announce$ NumTimes`: set heuristically inside `calculateManaCost` (CUM:1756-1766), on probes too. `TgtNum`: only in SpecialCardAi.java:912 (heuristic play test). `Exiled`, `Tapped`, `PseudoKicker`, `AdditionalCostPayTimes*`: grep finds no forge-ai handler (inferred: unset on a model cast).
- (read) Keyword costs: `addExtraKeywordCost` (CU:127). Casualty X goes through `pc.chooseNumber` (`GameActionUtil.java:638`, the bridged number tag); the rest use `chooseNumberForKeywordCost` (PCAi:1987).
- (read) Triggers and effect casts: `playStack` / `playNoStack` (CU:268-312) set no X. Any X comes from the heuristic's `doTrigger` / `canPlayFromEffectAI` (AiController.java:1541-1547).

### 9. The 999 guard and the reask loop — SETTLED: reasks and vetoes cannot reach it
- (read) `loopCount` increments once per non-null return of `chooseSpellAbilityToPlay` (`PhaseHandler.java:1205-1255`); null breaks the loop.
- (read) All reasks run inside one call (PCA:654-795, at most `REASK_CAP` = 8, PCA:109). A veto that ends the loop returns null (PCA:756-757, 776). So a call adds 0 or 1.
- (read) The counter is driven by returned picks. `playChosenSpellAbility` always returns true (PCAi:977-986), so a realized pick that then fails in the engine still counts and re-loops. The failed-cast mask exists for exactly that (Opt:329-339).
- (read) On trip: the loop exits at 999, logs "AI looped too much" (PhaseHandler.java:1255-1258), and priority passes as if the seat had passed. No draw, no cap reason.
- (read) The window cap counts once per `mainLoopStep`, not per iteration (PhaseHandler.java:1181-1186).
- (inferred) Census's 256-identical-callback tripwire (Census.java:115, 145-160) does not fire here, because each iteration records several different callbacks.

### 10. DrawAi:132 — SETTLED: probe-only, with two side effects
- (read) `DrawAi.willPayCosts` (DrawAi.java:121-146) builds the decision, calls `part.accept` for CostDiscard, and inspects the cards. `payAsDecided` is never called.
- (read) Side effects: for discard type "Hand" or "Random" the visitor calls the controller's `orderMoveToZoneList` (AiCostDecision.java:117-134), which is a bridged ORDER window, and "Random" draws RNG.
- (inferred) It is reached only from heuristic play tests (SpellAbilityAi.java:107, 201).

### 11. Mechanical count — audit confirmed except PCA
Script: `/home/tyrathalis/.cache/claude-tmp/claude-1000/s/163696535516/scratchpad/agentA/count.py`. All (read).
- **(a)** PC declares **112** abstract methods; `grep -c abstract` gives 113 with the class line.
- **(b)** Census has 111 `@Override`: **109 PC abstracts + 2 PCAi hooks** (`preparedTrigger` Census:227, `preparedCopy` Census:254). It does not override `chooseSticker` (PC:282), `chooseStickerNamePosition` (PC:286), `chooseCardToKeepStickers` (PC:288). Its header still says "109 abstract methods" (Census:2).
- **(c)** PCA has **12** `@Override`, all PC abstracts (the audit said 13, of which 11): `chooseSpellAbilityToPlay` (300), `mulliganKeepHand` (955), `tuckCardsViaMulligan` (973), `confirmTrigger` (993), `playTrigger` (1005), `chooseBinary(…,Boolean)` (1018), `chooseNumber(sa,title,min,max)` (1031), `chooseNumber(sa,title,List,Player)` (1044), `payCombatCost` (1091), `payManaCost` (6 args, 1105), `declareAttackers` (1636), `declareBlockers` (1658). PCA overrides neither hook.
- **(d)** PCAi has 119 `@Override` = 111 abstracts + 8 non-abstracts (`payCostDuringRoll`, PCAi:1482, lacks the annotation). PCAi methods that are not PC abstracts; none is wrapped by Census or PCA:
  - Overrides of PC concretes: `isAI` (98), `sideboardsByItself` (115), `getSideboardingReport` (120), `chooseNumber(sa,s,min,max,Map)` (1104), `chooseBinary(sa,q,kind,Map)` (1223), `complainCardsCantPlayWell` (1681), `cheatShuffle` (1725), `resetAtEndOfTurn` (1917).
  - PCAi-only public: `pilotsNonAggroDeck` (78), `setupAutoProfile` (82), `getAi` (94), `acceptsDrawOffer` (484; called from `forge-gui/.../DrawOfferCoordinator.java:45`), `playWithRollback` (1006).
  - The audit's unwrapped list (two param overloads, three stickers, `cheatShuffle`, `complainCardsCantPlayWell`, `resetAtEndOfTurn`) is correct. Add `acceptsDrawOffer` and `sideboardsByItself` as unwrapped heuristic answers.
- PC concretes PCAi inherits; each delegates to an abstract: `getAbilityToPlay(Card,List)` 99, `playedByTeammate` 107, `chooseSingleEntityForEffect` ×2 (158-159), `confirmAction` ×2 (168, 171), `reveal` ×4 (199-209), `orderedMoveToTopOfLibrary` 232, `chooseCardsToDiscardFrom` (5 args) 255, `chooseSomeType` (3 args) 276, `chooseSector` 289, `chooseSprocket` 297, `addKeywordCost` 320, `chooseBinary` (3 args) 330, `payManaCost` (5 args) 377, `getCostDecisionMaker` (3 args) 384, plus accessors and flags (91-97, 396-420).

### 12. Which target choices reach the TARGET surface — SETTLED
Common conditions for a `preparedTrigger` / `preparedCopy` window (read, Census:227-278, Surf:1026-1048, 1125-1150): the node targets and is not divided (Surf:955-959), has two or more candidates, TARGET is bridged, and not `min ≥ n && max ≥ n`. The heuristic's picks are the fallback.

| Path | TARGET can answer? | Evidence |
|---|---|---|
| Stack triggers via `orderAndPlaySimultaneousSa` | Yes, after the heuristic's `prepareSingleSa` succeeds | PCAi:1498-1502, 1564-1581 (read) |
| Copies | Yes, when `isMayChooseNewTargets` and the copy has targets; TargetingPlayer copies go through `setupTargets` → the `chooseTargetsFor` wrapper instead | PCAi:1513-1516, 1535-1537; Census:254-278, 281-294 (read) |
| `playSpellAbilityNoStack` (replacements `ReplacementHandler.java:409`; start-of-game `Player.java:3162, 3183`; opening hand `GameAction.java:2562`) | **No.** Census only records (59-63); PCAi:772-776 runs `doTrigger(effectSA, true)` then `playNoStack`, with no hook. Optional-trigger resolution passes `false` and re-targets nothing (`WrappedAbility.java:436`) | (read) |
| Mandatory `playTrigger` (`TriggerHandler.java:542`) | Yes, same hook | PCA:1007-1008 → PCAi:1583-1589 (read) |
| Non-mandatory bridged `playTrigger` | Yes, after the model's yes | PCA:1015 (read) |
| `playSaFromPlayEffect` | **No.** The heuristic's `canPlayFromEffectAI` sets targets, then `playStack`; no hook | PCAi:1607-1632; Census:98-104 (read) |

- (inferred) A Charm trigger whose modes the model chose reaches `preparedTrigger` with no targets (PCAi:1565-1572 returns before `doTrigger`). A node with exactly one candidate is skipped (Census:236), so nobody sets it and `MagicStack.java:269` aborts the trigger.

### Claim (i): the echo on a server decline — the audit is partly wrong
(read; `EchoDraw.java:21-47`; Grpc:186-189)
- **selectOne** (entity-one surface, number-from-list, M0 priority): uniform random index; the pay-class tag gives 0 (auto) (Grpc:199-210).
- **selectSet** (set, mode and target surfaces): **not random**. It returns the first `min` indices, `[0..min-1]`, or the empty set when `min` = 0 (Grpc:228-240). The audit's "random for set/mode/target" is wrong.
- **selectK** (tuck): random sample (Grpc:248-257).
- **bool** (mulligan, trigger, binary): random coin (Grpc:288-293).
- **intInRange** (number): uniform random in [min, max] (Grpc:301-307).
- **order** (order and damage surfaces): identity echo read as null, so the heuristic's line runs (Grpc:265-280).
- **priority CastPlan**: pass (Grpc:393-396). **attackMap / blockMap**: the empty map (Grpc:525-556, 592-595).
- (read) Every selectOne, selectK, bool and intInRange round trip draws the game RNG whether or not the echo is used (EchoDraw.java:8-13).

### Claim (ii): no decline on optional single picks — confirmed
- (read) `forceEntityOne` (Surf:767-788) and `forceZoneChange` (Surf:817-836) never receive `isOptional`; Census passes it only to the record (Census:357, 1192, 1198). `askOne` offers exactly the options and accepts only an index in range (Surf:243-257).
- (read) The companion pick (item 7) is one such optional window.
- (read) The only decline offered anywhere is on TARGET for an optional `chooseNewTargetsFor`: min 0, and an empty answer keeps the old targets (Surf:1163-1183). Set windows with `min` = 0 can answer empty.

---

## Appendix B: the survey subagent's report, unedited

None of it was rechecked by the session except where the sections above say measured.

Read-only audit at fork `2d10c8b369` (clean tree, nothing changed). Paths: `AI/` = `/home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/`; `G/` = `/home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/`. PCA = `AI/anvil/PlayerControllerAnvil.java`, PCAi = `AI/PlayerControllerAi.java`, Census = `AI/anvil/CensusPlayerController.java`, SAAi = `AI/SpellAbilityAi.java`, AiC = `AI/AiController.java`, CUM = `AI/ComputerUtilMana.java`, CU = `AI/ComputerUtil.java`, CUC = `AI/ComputerUtilCost.java`. AnvilRun is `/home/tyrathalis/Everything/Projects/forge/forge-gui-desktop/src/main/java/forge/view/AnvilRun.java`. Each claim is marked [read] or [inferred]. The 12-09 audit's PCA line numbers are stale at this pin; current ones are given.

### Corrections to the 12-09 audit

1. **Class 4, "Veto or failure of a pick".** The heuristic `canPlaySa` veto is not on the served mainline. `selectOnePick` runs only when the bridge returns no CastPlan (A.1).
2. **Class 2, "tier-2 wholesale heuristic attack".** The repair source is the engine's `AttackConstraints`, not `AiAttackController` (D).
3. **Class 2, the 50% random check in the attack-tax drop.** The coin flip is gated on `sa.isPwAbility()` (CUC:605-613 [read]). The attack-cost SA is an `EmptySa` (AiC:1781), so it does not fire there [inferred].
4. **Open item 6 (mana reservations).** Every writer of the `HELD_MANA_SOURCES_*` sets sits inside play-judgment code (C).
5. **Class 3 forge-game rows** are confirmed and complete for the grep patterns (F).

### A. SpellAbilityAi entry points

**Verdict: on the served mainline the model's priority pick is not vetoed by any `*Ai` class; the 153 classes reach the model seat through trigger and effect preparation, unbridged chooser callbacks, yes/no confirms, the mode gate and the optional-cost pre-filter.**

1. **Priority pick.**
   - PCA asks `bridge.priorityCastPlan` (PCA:671). A non-null plan goes to `oneShotCast` and `CastPlanRealizer.realize` (PCA:912). [read]
   - The realizer checks legality only: `canPlay`, `canCastTiming`, `isLegalAfterStack`, restrictions (`CastPlanRealizer.java:258-275`), plus `AnvilOptions.payableOrRescue` (:92, :108). It has no `canPlaySa` or `doTrigger` call. [read]
   - `selectOnePick` with its `canPlaySa` veto (PCA:837-849) runs only when the plan is null, which is when the server's hello lacks `one_shot_cast` (`GrpcBridge.java:352`). The model server sets it (`anvil/bridge/server.py:1145`). [read]
   - `-reask` (AnvilRun:283, PCA:106, cap 8 at PCA:109) re-asks after a realizer veto; without it a veto is a pass (PCA:756-757). The recipe of record sets `--reask` (`docs/generated/recipe-of-record.md:49`). [read]
   - `-vetofallback heuristic` (AnvilRun:499, PCA:728-736) is the one mainline flag that runs `canPlaySa` on the model's pick, through `heuristicRealize` (PCA:800-802). It is off by default and absent from the recipe line (`recipe-of-record.md:93`). [read]
   - `canPlaySa` also runs on search copies: `W_FORCE` at PCA:528 and `heuristicForce` at PCA:811-814. [read]
   - The comment at PCA:678 ("ran canPlaySa") is stale. [inferred]
2. **`canPlaySa`'s remaining callers on model-seat paths** (yes/no vetoes). AiC:1075-1126 runs deck-plan waits, `checkAiSpecificRestrictions`, the pact check, the buyback property, then `canPlayWithSubs`. [read]
   - Mode gate: `Surfaces.playableModes` calls it per mode (`AI/anvil/Surfaces.java:1490`). The gate defaults on (:84); a model answer outside the heuristic-playable set is deferred to CharmAi (:1434-1450). `-modegate off` is at AnvilRun:502. [read] The recipe line carries no `-modegate`, so generation runs gated. [inferred]
   - Splice: CU:107-115 re-runs `canPlaySa` and aborts the cast; `chooseCardsForSplice` (PCAi:1953-1977) uses `canPlayFromEffectAI` (AiC:1541-1547, which calls `doTrigger`). [read]
   - `playSaFromPlayEffect` (PCAi:1607-1630): `canPlayFromEffectAI` decides whether an optional free cast happens. Census only logs it (Census:98). [read] This is a real play-or-not decision.
3. **`doTrigger`** (AiC:3264, SAAi:180-262) chooses targets, modes and whether optional parts happen. Callers:
   - `prepareSingleSa` (PCAi:1579) for every trigger, from `orderAndPlaySimultaneousSa` (PCAi:1493) and `playTrigger`.
   - `playSpellAbilityNoStack` (PCAi:772-776; Census:60 logs only).
   - `chooseTargetsFor` (PCAi:1636) and `chooseNewTargetsForCopy` (PCAi:1545).
   - `chooseModeForAbility` (PCAi:1243).
   - `confirmTrigger` (PCAi:513), bypassed when the trigger tag is bridged (PCA:994, :1006). [read]
   - When the TARGET surface is served, the heuristic's targets are the "natural line" and the model re-targets (Census:228, :255, :281-292). [read]
   - A mandatory trigger whose `doTrigger` returns false is not played (PCAi:1500, :1585). The base returns false only when the ability is not fully targetable (SAAi:186); whether any of the 114 overrides can return false with targets available was not checked. [inferred]
4. **Chooser callbacks** (real choices among options; heuristic unless the Census surface is served):
   - `chooseSingleEntityForEffect` → `chooseSingleEntity` (PCAi:422; Census:355 ENTITY_ONE).
   - `chooseSingleSpellForEffect` → `chooseSingleSpellAbility` (PCAi:464).
   - `chooseCardName(faces)` (PCAi:1795; Census:1175, NAME surface).
   - `chooseCounterType` (PCAi:1295; Census:1005, log only).
   - `chooseCardFace`, `chooseCardState` (PCAi:1939, :1949).
   - The param overloads `chooseNumber` (PCAi:1106) and `chooseBinary` (PCAi:1225) are not overridden by PCA (PCA:1019, :1032, :1045 are the other signatures). The base `chooseBinary` is a coin flip (SAAi:381). [read]
5. **Yes/no:**
   - `confirmAction` → AiC:1500-1511, per API. Census:420 logs only; always heuristic.
   - `payCostToPreventEffect` → `willPayUnlessCost` (PCAi:1471), which reads `UnlessAI` (SAAi:406-422).
   - `willPayCosts` (SAAi:390) is reached inside `canPlay` (SAAi:106) and `doTriggerNoCostWithSubs` (SAAi:200), and for ward and tax at CUC:634, :646. [read]
6. **Pre-filter:** `chooseOptionalCosts` (PCAi:1983 → SAAi:425-468) decides the single optional-cost variant the mask offers (`ComputerUtilAbility.java:142`). It reads `NeedsToPlayKicked*` through `checkNeedsToPlayReqs` (SAAi:439) and `AIKickOnlyWithoutBaseTarget` (SAAi:445). [read]

Override counts across `AI/ability/*Ai.java` (153 files; grep on method declarations):

| Method | Classes | Examples |
|---|---|---|
| `doTriggerNoCost` | 114 | ActivateAbilityAi, AddTurnAi, AmassAi |
| `checkApiLogic` | 84 | AnimateAi, AlterAttributeAi |
| `canPlay` | 63 | AddPhaseAi, AddTurnAi |
| `chkDrawback` | 62 | AttachAi, AnimateAi |
| `confirmAction` | 51 | AmassAi, AnimateAi |
| `checkPhaseRestrictions` | 26 | ChangeZoneAi, AmassAi |
| `chooseSingleCard` | 26 | AttachAi, BondAi |
| `willPayUnlessCost` | 17 | ControlGainAi, CopySpellAbilityAi |
| `checkAiLogic` | 10 | ChooseCardAi, ChooseGenericAi |
| `chooseSinglePlayer` | 10 | CharmAi, ChoosePlayerAi |
| `willPayCosts` | 7 | DrawAi, LifeGainAi |
| `chooseSingleSpellAbility` | 5 | ChooseGenericAi, AssignGroupAi |
| `chooseSingleEntity` | 4 | DamageDealAi, PhasesAi |
| `chooseSingleAttackableEntity` | 4 | DigAi, TokenAi |
| `chooseNumber` | 4 | CountersRemoveAi, VoteAi |
| `chooseCounterType` | 4 | CountersPutAi, CountersMoveAi |
| `chooseBinary` | 2 | TimeTravelAi, CountersPutOrRemoveAi |
| `chooseCardName`, `chooseCardFace`, `chooseCardState`, `chooseOptionalCosts` | 1 each | ChooseCardNameAi, VentureAi, UnlockDoorAi, CharmAi |

### B. AILogic and AI:RemoveDeck

**Verdict: neither removes a spell from the model's priority mask. They shape the model seat through the optional-cost variant offered, the mode gate, payment composition, and every heuristic chooser, confirm and trigger-targeting path in A.**

- **Size.** Card scripts hold 362 distinct `AILogic$` values in 2,057 uses across 1,830 files (grep of `forge-gui/res/cardsfolder`). `AI/` has 287 reads of the param in 99 files, 80 of them under `ability/`, and about 359 distinct literals compared against a logic variable (rough regex). [read]
- **Other hints in scripts:** `AITgts$` 104, `AINoRecursiveCheck$` 48, `AIManaPref$` 12, `UnlessAI$` 10, `AILifeThreshold$` 8, `AIPhyrexianPayment$` 5; SVars `PlayMain1` 1,585, `NeedsToPlay(Var)` 515, `AIPreference` 250, `SacMe` 217. [read]
- **How it enters.** `canPlayWithoutRestrict` passes `AILogic` to `checkAiLogic` and `checkPhaseRestrictions` (SAAi:83-93); each `*Ai` class reads it directly. [read]
- **Mask.** `AnvilOptions.buildPriorityOptions` (`AI/anvil/AnvilOptions.java:309-383`) reads no AILogic or RemoveDeck. `AbilityKey.java:45` strips the AI params from ability keys. [read] The exceptions are the optional-cost pre-filter (A.6) and payability's `AI_SpellsNeedExtraMana` (AnvilOptions:108).
- **Payment** (mask payability and real payment): `AIManaPref` (CUM:280, :316-321), `AIPaymentPreference` (CUM:410), `AIPhyrexianPayment` (CUM:766-770), `AILifeThreshold` (CUM:2233, :2259), `AIXMax` (CUM:2156), `BlackLotus` on the mana source (CUM:749). [read]
- **Costs:** `AiCostDecision.java:549`, and the `AIPreference` SacCost SVar. [read]
- **RemoveDeck.**
  - `ComputerUtilAbility.java:412` and AiC:2199, :2878-2997 are only the heuristic's own sort and play choice.
  - On the model seat it acts in the engine random pools (`G/ability/effects/PlayEffect.java:145`, `CopyPermanentEffect.java:175`).
  - It also acts in heuristic choosers when their surface is unserved: `AI/ability/ChangeZoneAi.java:1666` (fetch list), `ControlGainAi.java:164`, `CopyPermanentAi.java:141`. [read]

### C. ComputerUtilMana.payManaCost

**Verdict: a greedy, shard-by-shard payer. The pay order is fixed by scoring rules; its judgment calls are which source, which colour, life for Phyrexian, and which sacrifice mana abilities are worth it. One RNG draw and one profile property are on the path.**

Order (CUM:627-925) [read]:
1. Clear the tap and sacrifice memory (:636); apply colour conversions.
2. Pay everything possible from floating mana (:667); floating mana is tried first on every pass (:684).
3. Pick the next shard: fewest sources first, then mono-colour, hybrid, Phyrexian, generic (:1554-1566). Converge switches generic shards to unpaid colours (:707-723).
4. Order the candidates.
   - `sortManaAbilities` (:158-296): the lowest card score goes first. A score is the mana-ability score, plus 13 for each non-mana ability and for being able to attack or block (:131-156).
   - On ties for generic, keep sources of the colours most needed by the hand (:177-190, :223-233).
   - Filter abilities go last unless free mana is short (:196-199, :262-267).
   - `AIManaPref` moves preferred shards to the front (:279-292).
   - Then `sparingSourcesFirst` (:976) and `requiredSourcesFirst` (:926).
5. `chooseManaAbility` (:310-452) skips:
   - the spell's own host (:372) and already-tapped sources (:375);
   - Animate, Pump and Attach self-defeating taps (:385-417);
   - sources failing `canPayShardWithSpellAbility`: combo-piece reservation (:1357), `isManaSourceReserved` (:1363), Lion's Eye Diamond with a kill piece in hand (:1370);
   - sacrifice sources that `ManaSacrifice.worthIt` rejects (:437; `AI/ManaSacrifice.java:75-92`);
   - sources failing `checkForManaSacrificeCost` and `checkTapTypeCost` (:443-446).
   - It prefers Cavern-style uncounterable mana for generic (:422-427).
6. Colour of any-colour mana is set as an "express choice": the colour shared with the shard (:1408-1413), reflected mana (:1432), or the largest amount for Nykthos-style sources (:1441-1464). `specifyManaCombo` loops `chooseColor` (PCAi:308-318).
7. With no source: pay 2 life for a Phyrexian shard if life is above 2 and the card's hint allows it (:755-788).
8. The mana ability's own costs are paid by `AiCostDecision` (:848). A Signet-style filter is pre-paid (:812).
9. On failure: refund and `sa.setSkip(true)` (:877-907).

Random and profile sites:
- `isManaSourceReserved` reads `AiProps.RESERVE_MANA_FOR_MAIN2_CHANCE` and calls `MyRandom.percentTrue` (CUM:1537-1539). The value is 100 in all six profiles (`forge-gui/res/ai/*.ai:109`), so the outcome is fixed, but `percentTrue` still draws from the game RNG (`forge-core/src/main/java/forge/util/MyRandom.java:102-103`). [read]
- The reservation sets are written only from play-judgment code (`ComputerUtilCard.java:1628`, `:1977`; `ability/DamageDealAi.java:274`, `FogAi.java:108`, `AttachAi.java:1456`). [read] On the model seat they are populated only through `doTrigger` paths or `canPlaySa` probes. [inferred]
- `AiCostDecision.java:192` shuffles gift recipients.
- The 50% planeswalker coin flip (CUC:612) is in `canPayCost`, not in `payManaCost`.

### D. Attack and block controllers

**Verdict: on a bridged window `AiAttackController` decides nothing and `AiBlockController` decides only the terminal block fallback. Requirement repair is engine code. The heuristic still owns exert, enlist, the attack-tax drop, and damage and order when those surfaces are unserved.**

- **Attack** (PCA:1637-1655; `AI/anvil/CombatRealizer.java:52-94`) [read]:
  - Each model assignment is kept if `CombatUtil.canAttack` holds, else dropped.
  - `removeUnpayableAttackers` (AiC:1774-1789) silently removes attackers whose tax fails `ComputerUtilCost.canPayCost`. These removals are not counted in `dropped`.
  - If invalid, tier 1 adds the missing entries of `AttackConstraints.getLegalAttackers()` (`G/combat/AttackConstraints.java:84`, engine code); tier 2 clears and uses that map wholesale.
- **Block** (PCA:1659-1675; CombatRealizer:116-196) [read]:
  - Illegal pairs are dropped.
  - Under-strength blocks on menace-style attackers are removed and counted as drops (:148-158).
  - Must-block requirements are force-added to a fixed point (:164-185).
  - If `validateBlocks` still fails, all of the seat's blocks are undone and `AiBlockController.assignBlockersForCombat` decides the whole window (:187-195).
- **Census fields** (PCA:1651-1653, :1672-1674) [read]:
  - `assign`: number of assignments in the model's map.
  - `applied`: assignments placed (for blocks, less the later removals).
  - `dropped`: illegal or unresolvable assignments discarded.
  - `forced`: entries added by the repair.
  - `fallback`: tier 2 (attack) or the AiBlockController handover (block).
- **Full heuristic combat** runs when the tag is unbridged (PCA:1638, :1660), or on a null bridge answer, logged `noShape` (PCA:1645-1648, :1667-1670). [read]
- **Still heuristic:**
  - `exertAttackers` (PCAi:546 → `AiAttackController.java:1777`) and `enlistAttackers` (PCAi:551); Census:465, :474 log only. [read]
  - `payCombatCost` (PCAi:1443).
  - `orderBlockers`, `orderBlocker`, `orderAttackers` → AiBlockController (PCAi:566-577) unless the ORDER surface is served.
  - `assignCombatDamage` → `distributeAIDamage` (PCAi:297) unless DAMAGE is served; then the model gives the order and `getEnoughDamageToKill` sets the amounts (`AI/anvil/Surfaces.java:1549`). [read]

### E. Multiplayer-only paths

**Verdict: with one opponent these are forced or one-option. A four-player track turns each into a real decision.**

- **Assist:** `choosePlayerToAssistPayment` and `helpPayForAssistSpell` return null (PCAi:380-398); engine at `G/cost/CostAdjustment.java:320-326`. [read]
- **"Choose an opponent/player":** `G/ability/effects/CharmEffect.java:283`, `ChoosePlayerEffect.java:50`, `G/GameAction.java:2876` → ChoosePlayerAi and `chooseSinglePlayer` (10 classes). A list of one never opens a surface window (`AI/anvil/Surfaces.java:1213`). [read]
- **Voting:** `vote` (PCAi:809; `G/ability/effects/VoteEffect.java:104`). Two-player votes still happen but reduce to a self-choice. [inferred]
- **Gift recipient:** random (`AiCostDecision.java:185-192`). `CostGainLife` recipient (:357). [read]
- **Attack defender:** the model's attack map names a defender (CombatRealizer:98-112). In two-player it matters only with planeswalkers or battles. [inferred]
- **Direction and AILogic branches on `getPlayers().size() > 2`:** AiC:3685, :3695. [read]
- **Team paths:** `playedByTeammate` (PCAi:1495); team attack handling at AiC:1755. [read]
- **Play or draw:** `chooseStartingPlayer` (PCAi:1074) is a two-option choice in two-player and N options in four-player.
- **Not located:** monarch, initiative, goad, and the trigger order among several opponents; `BecomeMonarchEffect` and `TakeInitiativeEffect` showed no chooser call in the grep. [inferred]

### F. Engine shortcuts for AI seats

**Verdict: the 12-09 Class 3 forge-game rows are all confirmed, and a grep for `isAI()`, `instanceof PlayerControllerAi` and `isGuiPlayer` in forge-game finds no behavioural site beyond them.**

| Site | Difference | Status |
|---|---|---|
| `G/Match.java:270, 284-285` | Sideboarding proxy | confirmed [read] |
| `G/GameAction.java:2513` | Spire colours chosen only for the AI, with `AILogic` set to `MostProminentInComputerDeck` | confirmed [read] |
| `G/ability/effects/CamouflageEffect.java:64` | The AI declares blocks normally, then they are randomized | confirmed [read] |
| `G/ability/effects/ChangeZoneEffect.java:1613` | No multi-select for the AI | confirmed [read] |
| `G/ability/effects/PlayEffect.java:145`, `CopyPermanentEffect.java:175` | RemAIDeck cards excluded from random pools | confirmed [read] |
| `G/phase/PhaseHandler.java:1255-1257` | The 999-action loop exit applies only to the AI | confirmed [read] |
| `G/player/PlayerView.java:57-61`, `Player.java:2635-2660` | Display and events only | confirmed [read] |

Additions (not keyed on `isAI()`):
- **Full-control flags** are empty for the AI (`G/player/PlayerController.java:74`, :399). So `Spell.java:113` and `AbilityActivated.java:102` require resources before a payment can start, and the layer-timestamp order is the engine's default (`G/GameActionUtil.java:909`, `ChangeZoneEffect.java:565`). [read] A human without full control gets the same. [inferred]
- **The AI cast path is a separate code path:** `ComputerUtil.handlePlayingSpellAbility` and `payComputerCosts` (CU:83-149) rather than the human `PlaySpellAbility`. It carries the failed-cast memory (CU:88-97) and `orderCosts` identity (`G/cost/CostPayment.java:142`). [read]
- **forge-ai guards on model-seat paths**, confirming the 12-09 list: CUM:395, :402, :1357, :1370, :1503; `ManaSacrifice.java:77`, :104; CU:87, :107. [read]

Not checked: the pin `24598437de` versus this pin for any of the above, and traffic.
