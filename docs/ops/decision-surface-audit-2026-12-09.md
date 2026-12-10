# Audit, 2026-12-09: every decision the heuristic makes for the model's seat

**Doc status:** record · a read-only audit of the fork at the pin `24598437de` by a subagent of the M13 scoping session, on the user's word of 12-09 ("track down all hidden items that the heuristic handles"). The agent's report follows unedited below the rule. It measured no traffic: the per-game rates it quotes are from [Neon's review](neon-scoping-review-2026-12-09.md) and are unverified. It did not audit the roughly 150 `SpellAbilityAi` classes one by one.

## What was checked here

| Finding | Checked by the session |
|---|---|
| A server decline returns the bridge's local echo, which is a random answer for most surfaces, not the heuristic's | **Confirmed**: `GrpcBridge.java` returns `echo` on `fallback`. What the echo draws for each tag is not rechecked |
| Play or draw is forced: the seat always plays first | **Confirmed**: `PlayerControllerAi.chooseStartingPlayer` returns the player |
| A number answer cannot exceed 17 | **Confirmed**: `X_CLASSES = 18` in `anvil/training/dataset.py`, with an overflow bucket |
| The priority options hold one optional-cost variant of each ability, chosen by the heuristic's `chooseOptionalCosts` | **Confirmed** at `ComputerUtilAbility.java:142` |
| Whether the payability mask calls `ComputerUtilCost.canPayCost` (the report's open item 5) | **Settled: it does not.** `AnvilOptions` calls `canPayManaCost` and `canPayAdditionalCosts`. The judgment calls inside the heuristic's auto-payer that `canPayManaCost` runs are as the report lists them and are not rechecked |
| Whether generation passes `-modegate off` (open item 1) | Not settled: no `modegate` appears in `selfplay.py` or the quickstart |
| Everything else | Not rechecked. The report marks what it inferred |

Its other eleven open items are listed at its end and are open.

---

READ-ONLY AUDIT: every heuristic decision on the PlayerControllerAnvil seat. Fork read as-is at /home/tyrathalis/Everything/Projects/forge; nothing was modified.

Abbreviations: PCA = /home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/PlayerControllerAnvil.java; PCAi = /home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/PlayerControllerAi.java; Census = /home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/CensusPlayerController.java; Surf = /home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/Surfaces.java; ACD = /home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/AiCostDecision.java; CU = /home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/ComputerUtil.java; CUM = .../forge/ai/ComputerUtilMana.java; CUC = .../forge/ai/ComputerUtilCost.java; PC = /home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/player/PlayerController.java.

## The facts that frame everything below

- **Class chain.** PlayerControllerAnvil extends CensusPlayerController, which extends PlayerControllerAi. Any method PCA does not override runs the Forge heuristic: either directly, or through a Census surface hook when that hook is not bridged.
- **When a window is bridged.** `bridged(tag)` needs two things: the tag is in the seat's served set, and the game is not a simulation copy that lacks both Obs and a SearchDirective. Copies without those play pure heuristic.
- **Server declines fall back to a random answer, not the heuristic.** Two paths:
  - GrpcBridge.roundTrip (/home/tyrathalis/Everything/Projects/forge/forge-gui-desktop/src/main/java/forge/anvil/GrpcBridge.java:186-188) returns the local echo whenever the server answers `fallback=true`.
  - server.py sets fallback=true on any model exception (/home/tyrathalis/Everything/Projects/Anvil/anvil/bridge/server.py:1276-1291). That includes the deliberate "nothing to decide" decline for trivial surface windows (/home/tyrathalis/Everything/Projects/Anvil/anvil/bridge/featurize.py:387-389).
  - The echo (EchoDraw) is random for select-one, bool and set-sample. For the pay tag it is option 0 (auto). For order it is null, so the natural heuristic line runs. For priority it is pass.
  - So declines are random answers, not heuristic ones, for one/set/mode/target/binary/trigger/number/mulligan. That should be written down.
- **Transport failure poisons the game.** On a deadline or a sequence mismatch the bridge throws (GrpcBridge:166-182). There is no silent heuristic fallback in that case.
- **NUMBER answers are clamped.** X_CLASSES is 18 (/home/tyrathalis/Everything/Projects/Anvil/anvil/training/dataset.py:105) and featurize clamps min and max into 0..17. Any number window with max above 17 cannot express values above 17. This is a hidden filter; it belongs in Class 5.

## Class 1: PlayerController abstract methods

PC has 112 abstract methods; the grep counts 113 lines including the class declaration. PCAi has 119 @Override. Census has 111 @Override. PCA overrides 13 methods, 11 of which are PC abstracts. The counts below are approximate: I bucketed them by hand from reading and did not re-count mechanically.

| Bucket | Count | Methods |
|---|---|---|
| Model-routed by PCA | 11 | chooseSpellAbilityToPlay (PCA:275, mtg.priority CastPlan); mulliganKeepHand (906, keep is forced after 12 mulligans); tuckCardsViaMulligan (924); confirmTrigger (944); playTrigger (956, only when not mandatory); chooseBinary (969); chooseNumber x2 (982, 995); payManaCost (1056, pay tag; the ledger says it is withheld, so it is auto in practice); declareAttackers (1587); declareBlockers (1609). payCombatCost (1042) only marks the nested pay window. |
| Surface-routed by Census (bridged only if the surf_* task is served) | about 21 | ORDER: orderSimultaneousSa, orderBlockers, orderAttackers, orderMoveToZoneList. DAMAGE: assignCombatDamage. ENTITY_SET: choosePermanentsToSacrifice, choosePermanentsToDestroy, chooseCardsForEffect, chooseEntitiesForEffect, chooseCardsToDiscardFrom, chooseCardsToDiscardToMaximumHandSize, chooseSpellAbilitiesForEffect (its set has no bridge; it loops single picks). ENTITY_ONE: chooseSingleEntityForEffect, chooseSingleSpellForEffect, chooseSingleCardForZoneChange. TARGET: chooseTargetsFor, chooseNewTargetsFor, chooseTarget, plus the preparedTrigger and preparedCopy hooks inside orderAndPlaySimultaneousSa (Census:228, 255). MODE: chooseModeForAbility. |
| Directive-only (heuristic on mainline) | 7 | arrangeForScry, arrangeForSurveil, chooseSomeType, chooseCardName(faces) (SCRY and NAME are not in SURF_BUILT); chooseCardsToDelve and chooseCardsForConvokeOrImprovise (CousinDirective, armed only during a directed payment); payCostToPreventEffect (forcePrevent probe only). |
| Non-decision, wrapper or unreachable | about 20 | reveal x2, notifyOfValue, revealAnte, revealAISkipCards, revealUnsupported, autoPassCancel, awaitNextInput, cancelAwaitNextInput (no-ops, PCAi:1924-1935); getCostDecisionMaker, applyManaToCost, chooseCardsForCost, confirmPayment (callers are only in the human-only PlaySpellAbility); chooseCardsForZoneChange (null for the AI; the AI takes the single-pick path); chooseSingleCardFace(predicate) (throws); cheatShuffle (inert by GameRules); resetAtEndOfTurn; complainCardsCantPlayWell. Also these execution wrappers, which contain hidden decisions covered in Class 2: playChosenSpellAbility, playSpellAbilityNoStack, playSaFromPlayEffect, orderAndPlaySimultaneousSa. |
| Heuristic-inherited (real decisions) | about 53 | Listed in the table below. |

Heuristic-inherited methods. Unless marked otherwise, reachable means a forge-game caller exists; I did not check whether the current card pool exercises it.

| Decision | Where | What the heuristic chooses | Reachable? | Now | Suggested v2 class |
|---|---|---|---|---|---|
| confirmAction | PCAi:468; 68 engine call sites in 51 files | Optional "you may" effects, OptionalDecider, repeat-optional | Yes, about 10/g together with replacement confirms (review C.9) | heuristic | CANDIDATE_LIST (yes/no) |
| confirmReplacementEffect | PCAi:534 | Optional replacements (aiShouldRun) | Yes | heuristic | CANDIDATE_LIST (yes/no) |
| confirmStaticApplication | callers Combat:767, 845, 857, 866; StaticAbilityManaConvert:43; StaticAbilitySurveilNum:28 | Whether an optional static applies | Yes | heuristic | CANDIDATE_LIST (yes/no) |
| confirmBidAction, announceRequirements (effect callers) | BidLifeEffect:28, 54; ChooseNumberEffect:72; PCAi:321 | Bid and announced numbers | Rare | heuristic | NUMERIC |
| chooseOptionalCosts | PCAi:1982, SpellAbilityAi:425; reached from ComputerUtilAbility:104-160 | Kicker, buyback, entwine and similar; it decides which variant enters the priority mask | Yes, 16/g (review) | heuristic, and it acts as a pre-filter | Merge into the CANDIDATE_LIST priority options: one option per optional-cost combination |
| getAbilityToPlay | callers PlayEffect:323, ChangeZoneEffect:1590, DiscoverEffect:106 | Which face or ability to cast for free | Yes, 0.1/g | heuristic | CANDIDATE_LIST |
| chooseSingleStaticAbility | PCAi:1369 (first option); CostAdjustment:231 | Which cost-adjusting static applies | Yes, 38/g, mostly n=1 | heuristic | Skip the n=1 case as NON_DECISION; otherwise CANDIDATE_LIST |
| chooseSingleReplacementEffect | PCAi:1364 | Order of applying replacements | Yes, 8/g | heuristic | CANDIDATE_LIST |
| chooseColor, chooseColorAllowColorless, chooseColors | PCAi:1249, 1259, 1278 | Color for effects and costs, and ACD CostChooseColor | Yes, 9.8/g | heuristic | CANDIDATE_LIST (enum) |
| specifyManaCombo | PCAi:308; ManaEffect:90, ManaReflectedEffect:70 | Color split of produced mana | Yes | heuristic | CANDIDATE_LIST or EXPLICIT_HANDOVER (payment plumbing, same as pay auto) |
| chooseManaFromPool | PCAi:794 (first); CostPayment:280 | Which pool mana to spend | Yes, 0.28/g | heuristic | EXPLICIT_HANDOVER (payment plumbing) |
| chooseCounterType | PCAi:1289 | Counter kind | Yes, 4/g | heuristic | CANDIDATE_LIST |
| chooseKeywordForPump | PCAi:1299 (random) | Granted keyword | Yes, 0.04/g | heuristic, random | CANDIDATE_LIST |
| chooseProtectionType | PCAi:1375; ProtectEffect:114, ProtectAllEffect:54 | Protection color | Yes | heuristic | CANDIDATE_LIST |
| chooseCardName(predicate) | PCAi:1799; ChooseCardNameEffect:131, CardFactoryUtil:166, 174 | Named card from the whole card DB | Yes, rare | heuristic | EXPLICIT_HANDOVER (unbounded candidate set) or a text candidate list |
| chooseSingleCardFace(faces) | PCAi:1938; VentureEffect:63 | Dungeon room or face | Yes | heuristic | CANDIDATE_LIST |
| chooseSingleCardState | PCAi:1948; UnlockDoorEffect:58-94 | Which door to unlock | Yes | heuristic | CANDIDATE_LIST |
| chooseCardsPile | PCAi:1646; TwoPilesEffect:111 | Fact-or-fiction piles | Yes | heuristic | CANDIDATE_LIST (2 options) |
| chooseCardsForEffectMultiple | PCAi:2064; DigMultipleEffect:84 | Multi-destination dig | Rare | heuristic | SEQUENTIAL |
| chooseCardsToDiscardUnlessType | PCAi:784; DiscardEffect:202 | Discard choice | Yes | heuristic | CANDIDATE_LIST |
| chooseCardsToRevealFromHand | PCAi:1068 (first N); DiscardEffect:231, RevealEffect:76 | What to reveal | Yes | heuristic | CANDIDATE_LIST (ENTITY_SET) |
| willPutCardOnTop | PCAi:639; ClashEffect:140 | Clash top or bottom | Yes | heuristic | CANDIDATE_LIST |
| vote | PCAi:809; VoteEffect:104 | Vote choice | Yes, 0.05/g | heuristic | CANDIDATE_LIST |
| chooseFlipResult | PCAi:1118; FlipCoinEffect:220 | Heads or tails call | Yes | heuristic | NON_DECISION in effect (no information); still CANDIDATE_LIST |
| payCostDuringRoll | PCAi:1482 (false); RollDiceEffect:164, 205 | Pay to modify a roll | Rare | forced false | CANDIDATE_LIST |
| Dice methods (reroll, modify, swap, ignore), chooseSector, chooseSprocket | PCAi:829-877 (mostly random) | Dice and Un-set choices | Rare, Un-sets | random | EXPLICIT_HANDOVER (out of pool) |
| chooseSticker, chooseStickerNamePosition, chooseCardToKeepStickers | PCAi:814-824; not wrapped by Census | Sticker choices | Un-set only | heuristic, and invisible to the census | EXPLICIT_HANDOVER (out of pool); wrap for visibility |
| chooseContraptionsToCrank | PCAi:372, via confirmTrigger | Contraptions | Un-set | bridged in effect (trigger tag) | EXPLICIT_HANDOVER |
| exertAttackers, enlistAttackers | PCAi:546, 551; PhaseHandler:656, 661 | Exert and enlist after attacks are declared | Yes, when the pool has them | heuristic | CANDIDATE_LIST (ENTITY_SET); could fold into the attack declaration |
| orderBlocker | PCAi:571; Combat:566 | Damage order for a newly added blocker | Yes, rare | heuristic | ORDER surface |
| divideShield | PCAi:302 (empty map); ReplacementHandler:777 | Prevention-shield split | Rare | forced empty | NUMERIC |
| helpPayForAssistSpell, choosePlayerToAssistPayment | PCAi:380, 398 (null); CostAdjustment:320, 326 | Assist (multiplayer) | Two-player: no | forced null | ENGINE_RULE or EXPLICIT_HANDOVER (multiplayer only) |
| payCombatCost body | PCAi:1443 (playNoStack, always pays if it can) | Pay a propaganda-style attack tax | Yes | heuristic, after CombatRealizer pre-drops unpayable attackers | Fold into the attack decision |
| chooseNumberForKeywordCost, addKeywordCost | PCAi:1987 (as many as affordable); PC:320; GameActionUtil.addExtraKeywordCost 617+ | Multikicker, replicate, conspire, offspring, squad and similar | Yes, 0.17/g | heuristic, applied after the model's cast choice | NUMERIC, or part of the CastPlan |
| chooseNumberForCostReduction | PCAi:2054 (max); CostAdjustment:483 | Optional cost-reduction amount | Rare | forced max | NUMERIC |
| orderCosts | PCAi:2059 (identity); only the human path calls it (CostPayment:142) | n/a | No | n/a | NON_DECISION |
| chooseCardsForSplice | PCAi:1953 (canPlayFromEffectAI) | Which splice cards to add | Yes, if splice is in the pool | heuristic, and can re-target or abort the model's cast (CU:107-115) | CANDIDATE_LIST (ENTITY_SET) |
| chooseStartingPlayer | PCAi:1074 (always self) | Play or draw | Yes, about 1/g when the coin flip is won | forced "play" | CANDIDATE_LIST (2 options) |
| chooseStartingHand | PCAi:1079; BackupPlanService:49 | Backup-plan hands | Variant only | heuristic | EXPLICIT_HANDOVER (variant) |
| chooseSaToActivateFromOpeningHand | PCAi:1095; GameAction:2554 | Leylines, Chancellors | Yes, 0.03/g | heuristic | CANDIDATE_LIST (ENTITY_SET) |
| sideboard, chooseCardsYouWonToAddToDeck | PCAi:168, 1731; Match:307, 463 | Between-games choices | Match mode or ante only | heuristic | EXPLICIT_HANDOVER (out of scope) |
| playTrigger (mandatory), playSpellAbilityNoStack, playSaFromPlayEffect | PCAi:1583, 772, 1607 | Trigger and effect targets via doTrigger; play-from-effect yes/no via canPlayFromEffectAI | Yes | heuristic inside the wrappers | Targets: TARGET surface; the yes/no: CANDIDATE_LIST |
| Overload chooseNumber(sa,s,min,max,params) | PCAi:1105; not wrapped by Census or PCA; callers CountersRemoveEffect:202, 262 and VoteEffect:101 | Counter removal count, vote count | Yes | heuristic; bypasses both the bridge and the census | NUMERIC; override it in PCA |
| Overload chooseBinary(sa,q,kind,params) | PCAi:1224; callers TimeTravelEffect:56, CountersPutOrRemoveEffect:138 | Time-travel and put-or-remove choice | Yes | heuristic; bypasses the bridge and the census | CANDIDATE_LIST; override it in PCA |

## Class 2: decisions made outside PlayerController

| Decision | Where | What it chooses | Reachable? | Now | Suggested v2 class |
|---|---|---|---|---|---|
| Non-mana cost payment for the model's own casts | CU:149 `payComputerCosts(new AiCostDecision(...))` inside handlePlayingSpellAbility (from playWithRollback, PCAi:1006) | All non-mana cost picks; see the ACD rows | Yes, every model cast that has additional costs | heuristic, not seen by Census or Obs | CANDIDATE_LIST per cost part (AnvilCostDecision), or EXPLICIT_HANDOVER with census logging |
| Non-mana costs for triggers, copies and play-effects | CU:289 playStack; CU:310 playNoStack | Same | Yes | heuristic | Same |
| Cost picks inside PCAi bodies | PCAi:1454 chooseCardsForCost, 1466, 1477 payCostToPreventEffect | Unless-cost payment choices | Yes, about 2.9/g | heuristic | Same; whether to pay at all is CANDIDATE_LIST |
| Costs of mana abilities | CUM:848, 1228 | Sacrifice or tap fodder for mana abilities | Yes | heuristic | EXPLICIT_HANDOVER (payment) unless pay classes cover it |
| Other AiCostDecision builders | DrawAi:132; anvil/ChoiceDirective:223; anvil/PaymentEnumerator:1155; CUC:97 (test only) | Probes | Probe-only (inferred for DrawAi: an AI-logic check) | heuristic | NON_DECISION (probes) |
| ACD CostBehold / CostBeholdExile | ACD:55, 63 | Best or worst creature | Yes, if in the pool | heuristic | CANDIDATE_LIST |
| ACD CostChooseColor | ACD:71, calls chooseColors | Color | Yes | heuristic | CANDIDATE_LIST |
| ACD CostChooseCreatureType | ACD:77, calls chooseSomeType (NAME, not bridged) | Creature type | Yes | heuristic | CANDIDATE_LIST |
| ACD CostCollectEvidence | ACD:83 | Graveyard cards to exile | Yes | heuristic | CANDIDATE_LIST (set) |
| ACD CostDiscard | ACD:91 | Discard choice; the Hand and Random cases go to the bridged ORDER surface | Yes | mostly heuristic | CANDIDATE_LIST (set) |
| ACD CostPromiseGift | ACD:185 (random player) | Gift recipient | Two-player: one opponent | forced | NON_DECISION in two-player games |
| ACD CostExile | ACD:198 (lowest CMC; library is the top N) | Exile fodder, including delve-like costs | Yes | heuristic | CANDIDATE_LIST (set) |
| ACD CostExiledMoveToGrave, CostExert, CostEnlist, CostGainControl | ACD:256, 277, 300, 333 | Power-based picks | Rare | heuristic | CANDIDATE_LIST |
| ACD CostForage | ACD:313 | Food or exile 3 | Yes, if in the pool | heuristic | CANDIDATE_LIST (2 modes, then a set) |
| ACD CostGainLife | ACD:357 (all opponents) | Recipient | Two-player: forced | forced | NON_DECISION |
| ACD CostPutCardToLib, CostReturn, CostReveal | ACD:405, 522, 533 | Which cards | Yes | heuristic | CANDIDATE_LIST |
| ACD CostPutCounter, CostBlight | ACD:442, 888 | Worst permanent | Yes | heuristic | CANDIDATE_LIST |
| ACD CostTapType | ACD:471 (chooseTapType, including crew power) | Crew and convoke-like taps | Yes (Vehicles) | heuristic | CANDIDATE_LIST (set) |
| ACD CostSacrifice | ACD:502 (chooseSacrificeType, AiController:3848) | Sacrifice fodder | Yes, high value | heuristic | CANDIDATE_LIST (set); top priority |
| ACD CostRemoveAnyCounter, CostRemoveCounter | ACD:601 (long ladder), 800 (first card with enough counters) | Counter source | Yes | heuristic | CANDIDATE_LIST |
| ACD CostUntapType, CostUnattach | ACD:854, 878 | Which permanents | Rare | heuristic | CANDIDATE_LIST |
| ACD forced visits (15) | CostAddMana, Damage, Draw, ExileFromStack, FlipCoin, RollDice, Mill, PartMana, PayLife, PayEnergy, PutCounterYou, Tap, Untap, PayShards, RevealChosen | No choice | n/a | forced | NON_DECISION |
| CostAdjustment inside payComputerCosts | CostAdjustment:231, 266, 320, 359, 391, 411, 483 | Static choice, delve, assist, convoke, offering, emerge, reduction | Yes | heuristic (delve and convoke are directive-only) | CANDIDATE_LIST, or fold into pay classes |
| Mana source selection | CUM payManaCost (reached at PCA:1295 autoPay) | Which lands and sources tap; reservation for main 2 | Yes, every payment | heuristic (pay head withheld) | EXPLICIT_HANDOVER (stated in the ledger) or the pay-class CANDIDATE_LIST |
| Effect and cost-modified payments | PCA payManaCost: effect=true non-combat, or PaymentEnumerator.costModified | Always auto | Yes | forced heuristic | EXPLICIT_HANDOVER |
| Keyword extra costs | GameActionUtil.addExtraKeywordCost:617+ (CU:127) | Conspire, replicate, squad and similar, yes or no and count. Casualty X goes through bridged chooseNumber | Yes | heuristic | NUMERIC |
| Charm modes on the model's cast | CU:129 CharmEffect.makeChoices; the CastPlanRealizer modal rung (CastPlanRealizer:75-98) drops the model's refs | Modes go to the MODE surface; mode targets are probably heuristic (inferred) | Yes | MODE surface gated by canPlaySa (Surf:84, 1457) unless -modegate off | CANDIDATE_LIST (MODE without the gate) plus TARGET |
| Divided damage on the model's cast | CastPlanRealizer:219-234 | Even split, remainder to the first target | Yes | forced default | NUMERIC (DAMAGE-style) |
| Divided targets on the TARGET surface | Surf targetOptions (955) returns empty | Handled by the heuristic | Yes | heuristic | NUMERIC |
| Host-level tie-breaking | CastPlanRealizer preferByKind | land > spell > ability | Only for pre-D2 checkpoints. server.py:979 sets host_level=False when sa_vocab_size>0 | deterministic | NON_DECISION for D2+ |
| Splice re-plan | CU:107-115 | Adds splice cards, resets targets, re-runs canPlaySa and may abort | Yes, if splice is in the pool | heuristic override of the model | ENGINE_RULE for legality only; drop the canPlaySa veto |
| Cast veto: failed-cast memory and runaway guard | CU:86 RunawayLoop.note (LIMIT 40), CU:88 hasFailedToCast, CU:93 hasLegalTargeting, CU:1454 RunawayLoop.exceeded | Refuses or records a cast | Yes | heuristic memory | ENGINE_RULE (keep the legality part; the memory part is heuristic) |
| Trigger targeting | PCAi:1493 orderAndPlaySimultaneousSa: prepareSingleSa, then doTrigger(sa,true); copies via chooseNewTargetsForCopy (1526) | Targets of the seat's triggers and copies | Yes, 24.6/g wrapper | TARGET surface via preparedTrigger/preparedCopy when served; otherwise heuristic | CANDIDATE_LIST (TARGET) |
| WrappedAbility optional triggers | WrappedAbility:431: confirmTrigger (bridged), then playSpellAbilityNoStack, then playNoStack with ACD | The yes/no is bridged; costs and targets are heuristic | Yes | mixed | As above |
| Replacement and start-of-game effects run via playSpellAbilityNoStack | ReplacementHandler:408; Player.java:3162 (MayEffectFromOpeningDeck), 3183 (start scripts) | doTrigger may decline optional parts or set targets (inferred) | Yes, the replacement path | heuristic | TARGET surface plus CANDIDATE_LIST |
| Attack: repair and payments | anvil/CombatRealizer.java:72 removeUnpayableAttackers (AiController:1774); tier-1 union, tier-2 wholesale heuristic attack (CombatRealizer:74-93); CUC canPayCost includes a 50% random check (CUC:~612) and willPayCosts for ward and tax (CUC:~635, 646) | Which model attackers survive | Yes | heuristic repair | ENGINE_RULE for the requirement repair; the payment drop goes to EXPLICIT_HANDOVER or into the attack mask |
| Combat fallback with no shape | PCA:1587/1609 call getAi().declareAttackers or declareBlockersFor | Full heuristic combat | Yes, on an empty bridge answer | heuristic | Should not occur; log it |
| DAMAGE surface realization | Surf:1709 (kill order converted to amounts via getEnoughDamageToKill) | Damage amounts | Yes | Model order, heuristic amounts | NUMERIC |
| AiCardMemory state | ACD constructor (PAYS_TAP_COST); CUM:1502 isManaSourceReserved; hasFailedToCast | Persistent heuristic state shaping options and payment | Yes | heuristic | EXPLICIT_HANDOVER (state) or remove |
| AiController.chooseModeForAbility | AiController:3841 returns null without a simPicker | n/a | Yes | n/a | n/a |
| Census loop breaker | Census.loopTripped (Census:127) forces the first or minimum option | Loop escape | Rare | forced | ENGINE_RULE |

## Class 3: engine shortcuts keyed on isAI() or instanceof

| Site | What differs for the AI seat | Reachable? | Suggested class |
|---|---|---|---|
| /home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/Match.java:270, 284-285 | Sideboarding path | Match mode only | EXPLICIT_HANDOVER |
| GameAction.java:2513 | Spire colors are chosen only for the AI (chooseColors, MostProminentInComputerDeck) | If Spires are in the pool | CANDIDATE_LIST |
| CamouflageEffect.java:64 | The AI's blocks are randomized | Rare | ENGINE_RULE (asymmetry to remove) |
| PlayEffect.java:145; CopyPermanentEffect.java:175 | Random pools exclude RemAIDecks cards | Rare | ENGINE_RULE (pool asymmetry) |
| ChangeZoneEffect.java:1613 | The AI gets repeated single picks instead of a multi-select. With Surf askOne (243) having no decline option, the model cannot "fail to find" | Yes, every fetch | CANDIDATE_LIST with an explicit "none" option |
| PhaseHandler.java:1255-1257 | 999-action loop guard applies only to the AI | Yes | ENGINE_RULE |
| PhaseHandler:1182; AnvilRun 878-880 | Window and turn cap end the game as a draw | Yes | ENGINE_RULE |
| PlayerView and Player event flags; forge-gui net code (FServerManager:987, DrawOfferCoordinator:44) | Display, net and draw offers | Desktop run: no (inferred) | NON_DECISION |
| forge-ai isAI and instanceof sites on model-seat paths | CU:87, 107; CUM:395, 402, 1357, 1370, 1503, 1708; ManaSacrifice:77, 104, 148, 157, 246; CUC:187, 265; GuardedAbilities:80, 97; ComputerUtilCard:1600, 1948, 1976 (shouldPumpCard); ComputerUtilAbility:444 (storm) | Mostly in the payability and payment heuristics (Class 5) | Yes | EXPLICIT_HANDOVER, or remove from the mask path |

## Class 4: auto-pass, priority, mulligan, play/draw and opening hand

| Decision | Where | Reachable? | Now | Suggested class |
|---|---|---|---|---|
| Priority every window | PCA:275 | Yes. The model is asked even when pass is the only option | model | CANDIDATE_LIST; auto-pass when only pass is legal is a candidate optimisation |
| Veto or failure of a pick | PCA selectOnePick (788) canPlaySa veto means pass; reaskOnVeto (REASK_CAP 8; harness passes --reask by default, /home/tyrathalis/Everything/Projects/Anvil/anvil/training/selfplay.py:754); heuristicRealize (751) only with -vetofallback heuristic (AnvilRun:499) | Yes | model plus heuristic veto | Make the veto ENGINE_RULE (legality only) |
| Engine phase skipping | PhaseHandler isSkippingPhase (265): untap, cleanup, no-attack steps | Yes | rules | ENGINE_RULE |
| autoPassCancel, awaitNextInput | PCAi:1924-1935, no-ops; GameAction:2420, PhaseHandler:483 | Yes, 41.9/g | no-op | NON_DECISION. The AI seat has no stops; every grant goes to the model |
| FullControl flags | PC:64-72, an empty set for the AI | Yes | engine default for cost order, cost-reduction order, mana shard and layer timestamp | ENGINE_RULE (documented) |
| Mulligan keep | PCA:906 (forced keep after 12) | Yes | model | CANDIDATE_LIST |
| Tuck | PCA:924 | Yes | model | SEQUENTIAL or set |
| Play/draw | PCAi:1074 always self; GameAction ~2426 | Yes, when the coin flip is won | forced | CANDIDATE_LIST |
| Opening-hand actions | GameAction:2554, 2562; PCAi:1095; Emissary's Ploy at GameAction:2503 uses the bridged chooseNumber(list) | Pool-dependent | heuristic | CANDIDATE_LIST |
| Companion choice | not located | unsure | unsure | see uncertainties |
| Upkeep untap choice | Untap.java:193 via chooseBinary UntapOrLeaveTapped | Yes | model (binary tag) | CANDIDATE_LIST |
| complainCardsCantPlayWell | Match:363, calls setupAutoProfile | Yes | non-decision with a profile side effect | NON_DECISION |
| AI profile | AnvilRun 917-1114 (Cautious, Default, Experimental, Reckless) | Yes | governs every heuristic fallback above | Must be stated on the handover list |

## Class 5: filtering done before the model sees its options

The priority option mask is built in AnvilOptions.buildPriorityOptions (/home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/AnvilOptions.java:302). It and the surfaces filter as follows:

1. **ComputerUtilCard.dedupeCards** (ComputerUtilCard:2445) collapses same-name cards in hand. This is a NON_DECISION if same-name cards are truly identical.
2. **ComputerUtilAbility.getSpellAbilities** (88) drops alternative-cost variants when the base cost is playable. This hides alternative costs such as evoke and dash from the model. Suggested: CANDIDATE_LIST, one option per variant.
3. **getOriginalAndAltCostAbilities** (ComputerUtilAbility:104-160) calls chooseOptionalCosts (heuristic). Only one optional-cost variant per SA reaches the model. This is the largest hidden filter.
4. **passesRestrictions** plus the **hasFailedToCast** memory (AnvilOptions:335). The memory part is heuristic state.
5. **Payability** (AnvilOptions:90): canPayManaCost plus canPayAdditionalCosts, run through the heuristic auto-payer, which carries several judgment calls:
   - reservation memory and a RESERVE_MANA_FOR_MAIN2_CHANCE random roll (CUM:1502)
   - ManaSacrifice worth checks (CUM:437, 1800)
   - Animate and Pump exclusions (CUM:395, 402)
   - command-zone combo and Lion's Eye Diamond guards (CUM:1357, 1370)
   - getAIPlayableMana exclusions (CUM:2273)

   The AnvilOptions comment claiming "none of the judgment calls" is only partly true. If canPayCost (CUC:560) is used anywhere on this path, it also carries a 50% random check and willPayCosts ward/tax judgments. I did not verify whether the mask calls it. Suggested: ENGINE_RULE legality-only payability.
6. **Land plays** are offered only via getAvailableLandsToPlay (main phase, empty stack). This is ENGINE_RULE.
7. **Mode gate**: Surf:84 defaults it on (playableModes uses canPlaySa). ADR-0111 says the served recipe carries -modegate off, but I found no -modegate in /home/tyrathalis/Everything/Projects/Anvil/anvil/training/selfplay.py, so production may run gated (unsure).
8. **ENTITY_ONE has no "none" option** (Surf:243), so optional single picks cannot be declined.
9. **askSet skips** windows with min≥n and max≥n (Surf:265). Python also returns None (and so declines) when lo==hi==n, or when hi<1 (/home/tyrathalis/Everything/Projects/Anvil/anvil/policy/surfaces.py:210-212). These are NON_DECISION.
10. **Size caps:**
    - SURF_MAX 12 clamps opt_min and opt_max. Above that, sets cannot choose more than 12.
    - ORDER and DAMAGE windows with n>12 are never asked; the heuristic handles them.
    - NUMBER is clamped to 0..17 (X_CLASSES 18).

    These are hidden truncations. Suggested: EXPLICIT_HANDOVER with census logging, or SEQUENTIAL.
11. **CombatRealizer**: the removeUnpayableAttackers pre-drop and the requirement repair (Class 2).
12. **Nontrivial gate**: a window needs n≥2 and max≥1 to be asked. This is NON_DECISION.

## Class 6: search and rollout copies (brief)

- GameCopier:339 keeps AnvilLobbyPlayer on copies, so PCA is reused. bridged() is false on copies that have no Obs and no SearchDirective, so they play pure heuristic. That makes rollout values heuristic-policy values.
- copyPayBridge defaults to false, so search copies pay auto.
- heuristicForce (PCA:762) rescues search copies.
- SCRY, NAME and forceSpellSet are directive-only on copies.
- -mc FlatMonteCarlo applies only to mcSeats (selfplay.py:2836).
- -bridgeseats leaves the other seat as a pure heuristic opponent.
- Probes use quietProbe (scratch RNG, AiCardMemory snapshot and restore).
- Suggested class: EXPLICIT_HANDOVER. Rollouts are heuristic by design; state it.

## The items I am least sure about, and what would settle each

1. **Whether the production arm passes -modegate off.** Settle by grepping the actual generation forge-args (selfplay `--forge-args` values in the launch scripts and run manifests, e.g. /home/tyrathalis/Everything/Projects/Anvil/scripts/launch_d6_run20.sh).
2. **Which surf_* tasks the production checkpoint serves.** Settle by reading checkpoint["config"]["surface_tasks"] and the server's advertised tag list (grpc.serverBridgedTags in a run log). Every surface row above is heuristic if its task is not served.
3. **Whether mana abilities can appear as priority options.** AnvilOptions has no isManaAbility filter; AbilityKey:274 handles them. Settle with an Obs log query for mana-ability options at priority.
4. **Who sets targets for Charm modes on the model path** (CharmAi/doTrigger, inferred). Settle by tracing CharmEffect.makeChoices to the target setting in a single game with Obs on.
5. **Whether the payability mask calls ComputerUtilCost.canPayCost**, with its 50% random and willPayCosts checks, or only canPayManaCost. Settle by reading AnvilOptions.payable and canPayAdditionalCosts in full.
6. **Whether AiCardMemory mana reservations (HELD_MANA_SOURCES_*) get populated for the model seat** by heuristic paths such as doTrigger and the AI logic in canPlaySa probes. Settle with a census counter on AiCardMemory writes for the seat.
7. **The companion choice path.** Not located. Settle by grepping forge-game for companion selection at match start.
8. **announceRequirements on the model cast path.** The forge-game callers found are human-only PlaySpellAbility plus effect sites. Settle by checking whether the AI cast path announces X or other values anywhere besides the CastPlan.
9. **How the 999-action loop guard (PhaseHandler:1255) interacts with the reask loop.** Settle by reading the guard body against REASK_CAP.
10. **DrawAi:132 AiCostDecision.** I assumed it is probe-only. Settle by reading the context.
11. **The method counts in Class 1** were bucketed by hand and are approximate (±2). Settle with a mechanical diff of PC abstract signatures against the Census and PCA override lists.
12. **Whether Census wraps playSpellAbilityNoStack and the doTrigger targets** in a way that reaches the TARGET surface for replacement effects. I only verified preparedTrigger and preparedCopy. Settle by reading Census around playSpellAbilityNoStack.

## What was not covered

- **The SpellAbilityAi subclasses (about 150 *Ai classes).** I did not audit them one by one. They are reached through doTrigger, canPlaySa (veto and mode gate), chooseSingle*, and the PCAi overload bodies. I treat them in aggregate as "heuristic logic behind the inherited methods above".
- **The internals of ComputerUtilMana.payManaCost source choice**, beyond the filters listed.
- **AiBlockController and AiAttackController internals**, beyond their use as the tier-2 fallback.
- **Per-card AILogic SVars.**
- **Multiplayer-only paths**, beyond noting them.
- **forge-gui human paths.**
- **Traffic.** I made no runtime measurements; the per-game rates quoted come from the 2026-12-09 review (/home/tyrathalis/Everything/Projects/Anvil/docs/ops/neon-scoping-review-2026-12-09.md, section 9) and are unverified here.

## How the 2026-12-09 review holds up

I confirmed its AiCostDecision findings at CU:149, 289 and 310 (41 visit methods), and that scry, surveil and chooseOptionalCosts run heuristic. Corrections and additions:

- **Abstract count.** PC has 112 abstract methods on this tree, not 109. The Census header also still says 109.
- **Unwrapped methods.** The methods not wrapped by Census are the two param overloads (chooseNumber and chooseBinary with params), the three sticker methods, cheatShuffle, complainCardsCantPlayWell and resetAtEndOfTurn.
- **New findings not in the review:**
  - The optional-cost and alternative-cost pre-filter on the mask.
  - Random-echo fallback on server decline.
  - The NUMBER clamp at 17.
  - No "none" option on single picks.
  - Splice re-planning of the model's cast.
  - The even split for divided damage.
  - Forced play-first.
  - CombatRealizer's unpayable-attacker drop.
