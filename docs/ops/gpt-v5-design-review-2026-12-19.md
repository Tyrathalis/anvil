# GPT review, 2026-12-19 (12:22): interface version 5's design and bar, before it is built

**Doc status:** record · an independent review by GPT-6.3 Astra (through `codex exec` in a read-only sandbox: it ran read-only commands and wrote nothing), with the launching session's check of its findings on top. The user asked on 12-19 that Astra review the present state and the version 5 plan in place of the review of version 4 that `O-121` held. Astra's report follows unedited below the rule. Its brief and log are in `data/runs/gpt-2026-12-19-v5-design/`.

## What was checked here

Astra ran from 12:09 to 12:22 (13 minutes, by the launching shell's clock) at Anvil `d8dd9b1` and the fork's pin `b1d42d8011`. It built nothing and played no game. Its verdict is to revise points 1 to 5, 10 and 13 to 21 of the design before the records are frozen. The session took what changes a decision of the build and is cheap, and did not take the redesign of the records as a tree of procedures. Version 5 was in building when the report came; nothing built was thrown away for it. **The user ruled 12-19** that the redesign does not hold version 5 up and that the whole proposal is kept for deeper consideration after M14: it is the registry's `O-184`, and the report below is its full text.

| # | Astra's finding | Checked here |
|---|---|---|
| 1 | A call id alone does not say which invocation an ask's own invocation was made inside (a colour asked during a payment, a payment inside a payment) | **Accepted in part.** An ask carries `par`, the call it was made inside, beside `call`, `ci` and `catt`. A tree of procedure records with rows that open and close each one is **not adopted**: the reader needs the earlier answers of the same procedure and the exclusion of refused attempts, and the four fields and the `redo` mark give both |
| 1 | In the served run, game 12's blocker asks hold four answers of refused attempts, and game 18 joins two adjacent calls of one callback | **Not recomputed.** Both are what `call` and the `redo` mark of version 5 are for |
| 1 | An undone action closes the whole priority option (`opt.sameAs()`), which holds none of the targets, modes, X or payment picks that followed, so another continuation of the same spell is closed with it until the seat commits or passes | **Confirmed in the code** (`V2Controller.playChosenSpellAbility`). With the seat paying, a payment that runs out of sources closes a spell that another payment would cast. Routed as `O-181`; the count of dead-end payments is read on the first frames before anything is built for it |
| 1 | A land play takes no mark and writes `commit` whatever the engine returned | **Confirmed in the code.** The mark now says what the engine returned |
| 2 | A payment at resolution has no mark: a seat that agrees to pay, pays a part (life) and then cannot pay the mana keeps the loss (Mundungu) | **Accepted as a limit.** It is the engine's behaviour for a person who stops midway. Where the seat's payment runs out of sources outside an action it chose, the heuristic pays what is left where it can, and the case is counted (`pay_rest_stock`, `pay_failed_unmarked`). An undo beneath a running effect is not built: the undo's proof is of the game at priority |
| 3 | The listing's mana test closes a payable spell: mana that cannot be spent on the spell (Thran Turbine) can pay a filter land's own cost (Shimmering Grotto), and the test counts it for nothing | **Confirmed in the code** (`V2Check.pay1`: such mana is left out of the reach, and a source's cost is taken off what it makes). **Fixed in version 5's build:** a unit that may not be spent on the option is counted towards what sources cost to activate. `O-182`, with a hand-built case in the fork's tests |
| 3 | A person's payment has no choice of which part a unit pays: the engine assigns by priority | **Agrees with the design** (point 13: the engine puts the mana on the parts) |
| 3 | Sources in a hand count (Simian Spirit Guide); K'rrik pays black parts with life | **Both are in the build.** The sources are those of the listing's own cards, a hand among them, and `life` is offered for a black part under that static. Point 13's text is corrected |
| 3 | `Mana.equals` ignores snow, so the pool can remove an ordinary unit while crediting a snow one | **Not checked.** It is the engine's, upstream of the fork. Routed to the upstream worklist as `O-183` |
| 3 | Two alike lands are not interchangeable when one is enchanted (Wild Growth), and other things can tell sources apart | **Accepted.** A source is merged only when nothing is attached to it or it to anything, it is not in combat, the stack does not name it, it holds no choice, and its types, keywords and abilities are those of its twin. Point 14's text is corrected. Merges are counted |
| 3 | Convoke asks a person the colour a card of several colours pays | **In the build.** Point 16's text is corrected |
| 4 | The forty cost parts, their forms and their conditions | **Agrees with the port** of the person's cost decisions (`V2CostDecision`, by a subagent, read against `HumanCostDecision`). The seventeen `unread` parts are filled from it |
| 4 | A yes or no on a cost with no amount hides the decision | **Accepted in part.** A yes or no that decides a payment says the mana it would pay (`need`), and is not asked where the bound shows the cost cannot be paid. A part's own confirmation is no ask at all: the seat chose to pay when it chose the action or said yes. An amount other than mana that the engine computes is not in the ask, which names the ability and no more; that is left with the redesign (`O-184`) |
| 4 | A fixed order of cost parts is a real restriction (Natural Order with Lys Alana Dignitary) | **Agrees with the record** (the setting `asks.cost_order`, and `O-168`) |
| 5 | Targets: another player may choose (Arena), several nodes, tests that read the targets chosen before, `DividedUpTo`, keeping old targets, abilities on the stack against cards on it | **All in the build** as designed, by a port of `TargetSelection` and `InputSelectTargets`. A set is applied in pick order under the person's tests and a refused set is asked again |
| 5 | A stack entry's own targets drop a target that is a spell or ability | **Confirmed in the code** (`V2Snap`). The entry now names it by host and place |
| 5 | "The frame holds no engine object id" is not true of `e` and of labels | **Wording corrected.** A card's id is counted within its game and is the frame's own name for it. What was dropped (`eng`, `si`) is counted across the games of a worker |
| 5 | Trample damage: a division of 4 and 0 among two blockers of toughness 2 is not legal once the defender is given damage | **Accepted;** point 19 is built from the engine's own test of an assignment, and the ranges are checked against it |
| 6 | The swap test catches a wrong value of none of `need`, `at`, `f.n`, `ph`, `cdmg` | **Passed to the Python build** as a case for each in the swap test |
| 6 | 22,360 asks hold library placeholders the asked seat cannot see | **Not recomputed.** Passed to the Python build to check whether their count tells a seat what it could not know |
| 7 | The frame check's self-test prints failures and exits zero, and is skipped under six games; `check_frame` took a deleted `commit` | **Passed to the Python build:** a surviving weakened reader is a nonzero exit, and the marks get weakened readers of their own |
| 7 | The wire report compares headers with the checkpoint and commit taken out, and the restart arm ignores ids | **Agrees with `O-172`;** the bar of version 5 already has the restart arm compared whole but for wall time |
| 7 | No `stock:` count can hide heuristic work behind coverage, probes and faults | **Accepted in the bar:** each new surface is also counted by its model-answered asks, and must be above zero |
| 7 | The proof's fit holds no label of the new tasks | **Agrees with the plan:** the served arm's fit is made from the random arm's frames, for the proof alone |
| 7 | Every game record's `pool` is empty | **To be checked on the first frames of version 5** and fixed in the driver if so |
| 8 | Five statements of the controller's document are too strong | **Taken into the document's rewrite** at version 5's close |

**Not adopted, with the reason.** The replacement of points 1 to 5 by a tree of procedures with parent, root, chooser, occurrence and outcome on rows of their own is more than the reader uses, and each row is a new way for the two sides to disagree. An undo at a mark taken beneath a resolving effect is not built, for the reason Astra gives itself: the undo's proof does not cover a Java caller that is still running. A choice of which part a unit of mana pays is not added: a person has none.

---

**Verdict [I] — Revise before building.** Keep the engine’s cast path, the existing undo machinery and the decision to ask for individual mana sources without a cancel. Replace points **1–5, 10, 13–21** before freezing the records. Tighten **6–9, 11–12 and 22–24** and the proof alongside them. The most expensive mistakes would be collecting games with ambiguous histories, treating a partially paid resolution as a declined payment, and permanently hiding legal plays.

[R] I reviewed Anvil `d8dd9b1`, Forge `b1d42d8011` in `../forge`, the wire-proof jar and the seven recorded arms. [C] I streamed 1,680 frames and exercised reader functions in memory. I built nothing and played no games. Card examples below are code-derived unless identified as recorded games.

**[R]** Read directly. **[C]** Recomputed or derived from implementation. **[I]** Assessment or proposed replacement.

## 1. The reader needs a tree of decisions

[C] The proposed call definition fails on existing games. These are records from `served-a`, without a priority action.

| Game | Actual sequence or reader result |
|---|---|
| 169 | `dec198 payCostToPreventEffect → dec199 chooseSingleReplacementEffect → ret199 → events → ret198` |
| 187 | `playSaFromPlayEffect` 722 contains `chooseColor` 723. Another play 957 contains `chooseSingleStaticAbility` 958. |
| 12 | Blocker asks 352–357 repeat subjects 3 and 229 three times. At 356 the reader retains four answers from refused attempts. |
| 18 | Consecutive `chooseSingleEntityForEffect` calls 310 and 311 have the same host and key but different candidates. Adjacency joins separate invocations. |

[R] `CostPayment:147–166` calls the visitor **after** `getCostDecisionMaker` returns. `payManaCost` calls `applyManaToCost`, which can recursively play and pay another ability. `V2Recorder:183–201` can manufacture a priority ask for an extra play. A declaration retries inside one invocation.

[C] Thus an ask can be inside two or more controller invocations, or have no corresponding invocation. A chooser can also be another seat. `act` alone cannot identify the relevant earlier answers. `V2Frame:419–425` and `SeatView.feed` already treat another seat’s open action differently.

**Replace 1–5 [I]**

| Point | Wording |
|---|---|
| 1 | Each ask belongs to exactly one immediate logical procedure, which may be synthetic. Record its parent, root action or effect, chooser, occurrence, attempt and step. Record procedure opening and completion. Give each observer local identities, without gaps revealing other calls. |
| 2 | A retry closes a specified attempt and its affected descendants. Link its successor explicitly. Record acceptance, refusal, abandonment and fallback, including a fallback with different steps. Retain the attempted answer separately from what was applied. |
| 3 | Distinguish exact restoration, engine rollback and committed effects. Record which disclosures and changes survive. Restore reader history, aliases and knowledge consistently with the writer. Do not replay a decision across newly acquired private information. |
| 4 | Give every attempted ask a record, including failure to construct it. Link the fault to its fallback and outcome. An absent answer is neither an empty pick nor a training label. |
| 5 | Record the interruption point and abort every open ancestor. Permit an interruption before the first ask. Require a specific reason for an unanswered ask. |

[R] `V2Wire:157–174` can lose the session at opening. [C] Restart game 2 has a `PlayerControl` event after its unanswered ask. “A `wire_void` game ends on the ask it was lost in” is too strong.

[R] `V2Asks:124–135,282–315` can turn a required empty choice into a forced empty set or fault without writing a decision. `sources.py` expects an answer. [I] Change both readers, replay, attribution and loss masking together.

### The existing undo closes too much

[R] `V2Controller:349–355,556–572` closes `opt.sameAs()`, the priority option, after failure. Its identity does not include the subsequent target, mode, X or payment picks. This violates contracts §2.2.10.

[C] Seven served-a seat-0 undos contain inner asks. Game 56 chooses Kolaghan’s Command at 141, modes `[2,0]` at 142, fails in payment and loses the Command option at 143. This establishes the closure, without establishing another payable line on that board.

[I] Close the failed continuation at its decision prefix. Test that a different continuation of the same spell remains playable. Move the protection boundary ahead of priority fallback deliberation. Cover land plays too — `V2Controller:446–454` takes no mark and writes commit regardless of the returned boolean.

## 2. Resolution needs its own failure contract

[R] `PlaySpellAbility.payCostDuringAbilityResolve:181–423` pays nonmana parts immediately, sometimes ignores `payAsDecided`’s result, defers mana and refunds mana on failure. `CostPartMana.canPay:118` always returns true.

[C] **Mundungu** has `UnlessCost$ 1 PayLife<1>`. A player who accepts the life payment and then cannot supply `{1}` can lose a life and still have the spell countered. No priority mark protects this resolution. Sacrifices, discards, triggers and random draws are more serious versions of the same problem.

**Replace 20–21 [I]** “Ask an optional acceptance exactly once, of its actual decider. Preserve mandatory plays. Execute the following play or payment through the seat’s procedures. Before a fallible payment mutates state, establish a proved restoration boundary or stage the payment atomically. On failure preserve only explicitly committed effects. A failure without a trustworthy restoration voids the game.”

[R] The necessary routing is broader than those two callbacks.

| Engine road | Required implementation |
|---|---|
| `PlayerControllerHuman:242,2603–2641`, `WrappedAbility:431–436` | Preserve the inverted old-target flag, wrapper confirmation and no-stack resolution. Avoid asking “may” twice. |
| Simultaneous abilities | Order, play in reverse, skip teammate plays, prepare noncopied triggers, move copied spells to the stack zone, optionally retarget, then add them. |
| `PlayEffect`, `PlaySpellAbility:141,679–736` | Preserve earlier acceptance, optional costs outside priority, announcements, modes, targets, payment, stack freezing and cleanup. |
| `V2Base:63–90`, `V2Controller.stock`, `PlayerControllerAi` | Replace the installed-AI interval and AI preparation paths. Instrument actual nested dispatch independently. Cover combat costs, roll payments, replacement effects and mana combinations too. |

[I] A restoration performed underneath a still-running Java caller needs a separate proof. The settled-priority proof cannot establish that caller’s local references are valid afterward.

## 3. The mana bound already hides a payable spell

[C] **Thran Turbine, Shimmering Grotto, Opt.** During upkeep float the Turbine’s two restricted colorless mana. Have only the Grotto untapped.

1. Spend one restricted mana activating the Grotto’s `{1}, {T}` ability. `AbilityManaPart:394` permits this nonspell payment.
2. Produce blue, cast Opt and retain one restricted mana.
3. `V2Check:851–855` excludes both floating units against Opt. Lines 872–946 group the Grotto’s two tap abilities and drop its filter because other available production is zero. The remaining colorless ability cannot cover blue.

[C] This is a false negative in the existing listing under those conditions. Pre-activating the filter at priority under v5 could work around it. It does not make the direct cast payable in the listing.

[R] The controller document says “Each test closes only what it can show, and leaves open what it cannot tell.” [I] Withdraw that guarantee pending a fix. A resource unusable for the final spell may pay an intermediate activation.

### What the human payment actually permits

| Subject | [R] Engine behavior and [C] consequence |
|---|---|
| Shard assignment | `ManaCostBeingPaid:492–584` selects by priority. Matching ordinary monocolor precedes matching two-brid, Phyrexian, ordinary hybrid and generic. Off-color two-brid can leave another generic owed. The GUI has no general shard picker. Activation order matters. |
| Production | `InputPayMana:128–141,254–372` includes alternative abilities, express-color selection, ordinary color and combination choices. Simian Spirit Guide works from hand. A permanent-only list misses it. |
| Floating mana | The GUI spends by color and takes the first restriction-compatible unit before testing need. Generated mana normally applies immediately. Full control can suppress that. Excess, triggered, restricted, persistent and combat mana can remain. |
| Life | `InputPayManaOfCostPayment:40–65` accumulates life debt and checks the total. Phyrexian comes first. **K’rrik** permits Dark Ritual for two life without a Phyrexian symbol. Point 13 cannot express that payment. |
| X | Announcements and restrictions precede payment. The engine tracks X units and colors separately, including distinct-color X. Identical unpaid symbols can have different legal next spends. |
| Snow | `Mana.equals:39–76` ignores snow for otherwise equivalent ordinary and snow Forest mana. I checked the jar bytecode too. `ManaPool:195–263` removes by equality from an ordered multimap. Float ordinary green, then generate snow green paying **Arcum’s Astrolabe**. It can remove ordinary green while crediting snow, leaving snow available again. Spending by color can also fail on the first ordinary unit despite a later snow unit. |
| Nested costs | `CostPartMana:161–174` saves the matrix. The input pushes the paid-for ability, installs the current cost and cleans up. Nested activation needs independent residual costs, conversion, restrictions and life accounting. |

**Replace 10, 13 and 15 [I]** “Record each payment occurrence, beneficiary, payer, residual shards including X provenance, relevant spent colors, conversion and pending life. Offer legal activations from all permitted zones, floating units distinguished by spending consequences, and every permitted life substitution. Record production choices, actual units consumed, credited shards and remainder. Preserve engine assignment where automatic. Recompute after each choice. Close only when impossibility holds across intermediate activations and all permitted continuations. Unknown remains open.”

[I] Keep no cancel. Bound recursive activation and distinguish a proved dead end from an incomplete search. Fix or explicitly isolate the snow-removal defect before relying on the engine as the oracle.

### Alike sources are not interchangeable

[C] Enchant the second of two otherwise identical Forests with **Wild Growth**. `V2Snap:228–235` puts `att` on the Aura. Both Forest records can still match. The Aura’s `TapsForMana` trigger adds green only for the second. Forcing the first loses a choice about floating mana and which land remains untapped.

[R] Incoming attachments, Aura choices such as Utopia Sprawl’s color, targets, grants, remembered objects, delayed triggers, timestamps and activation history can distinguish sources.

**Replace 14 [I]** “Merge only a certified exchangeable class, including incoming relationships and effects. Otherwise retain individual public occurrences. Never reveal hidden distinctions through grouping, counts or representative selection.”

**Replace 16 and 22 [I]** “At actual adjustment calls record reduction order, offering, emerge, Assist, delve, improvise, waterbend and convoke as applicable. Record convoking card and chosen color and resulting shard. Separate probes. At priority apply the recorded plain-tap switch to complete abilities including side effects.”

[R] “The part a convoking creature pays is the engine’s rule” omits the explicit multicolor prompt in `InputSelectCardsForConvokeOrImprovise:95–115`. V4 `V2Opt:602` excludes every mana ability.

## 4. Cost decisions require substeps

[R] All 40 visitor methods are below. `?` means catalogue `unread`. Forms describe the human visitor, including conditional confirmations. Resolution has additional branches in `PlaySpellAbility:181–423`. `H` denotes `HumanCostDecision.java`.

| Cost prefix omitted | V4 | Human form [R] | Context or constraint [R/C] |
|---|---|---|---|
| AddMana | none | None, resolution yes/no | Computed amount, H41 |
| Behold, BeholdExile | ? | Set | Hand and battlefield, reveal or exile consequence, H1011 |
| Blight | ? | PutCounter branches | H911 |
| ChooseColor | one | Set of exactly N | H46 |
| ChooseCreatureType | one | One | H53 |
| CollectEvidence | ? | Set | Total mana value threshold, H62 |
| Damage, Draw | none | Yes/no | Amount and affected players, H179–218 |
| Discard | set | None, yes/no, set or sequence | Source, last, random, whole hand, ordering, shared/different properties, H78 |
| Enlist | ? | One | Eligible creature, H594 |
| Exert | ? | Yes/no or set | Source versus candidates, H562 |
| Exile | set | None, yes/no, set or sequence | Source, all, top, owner, shared properties, mana value and symbols, H220–408,459 |
| ExileFromStack | ? | Successive one or forced all | Stack occurrences, H409 |
| ExiledMoveToGrave | ? | Set | Eligible exile group, H533 |
| FlipCoin, RollDice | none | Yes/no | Count and die, H610,651 |
| Forage | ? | Sequence | Food confirmation and one Food, otherwise three graveyard cards, H621 |
| GainControl | ? | Set | H662 reads own battlefield, `CostGainControl.canPay` reads wider |
| GainLife | ? | One player or forced all | Amount and eligible recipients, H680 |
| Mill | none | Yes/no | Amount, H703 |
| PartMana | pay | Sequence | Payment state above, H769 |
| PayEnergy, PayShards | none | Yes/no | Amount and available resource, H747–767 |
| PayLife | none | None if mandatory, otherwise yes/no | Amount, H720 |
| PromiseGift | ? | One player | H775 |
| PutCardToLib | set | Yes/no, set or sequence | Source, hand, owner then picks, destination order, H788 |
| PutCounter | ? | None, yes/no or one | Source, UnlessCost, type and quantity, H870 |
| PutCounterYou | ? | Yes/no | Type and quantity, H902 |
| RemoveAnyCounter | ? | Sequence | Repeated card and type per unit, allocation table, H1043 |
| RemoveCounter | set | None, yes/no or one, then type and number sequence | Original host, all, fixed type or card controller chooses allocation, H1177 |
| Return | set | Source yes/no or set | H916 |
| Reveal | set | Forced or set | Source, hand and same-color conditions, H946 |
| RevealChosen | ? | None | Earlier choice, H1038 |
| Sacrifice | set | Yes/no, forced, set or sequence | Original host, all, different names, H1293 |
| Tap, Untap | none | None | H1365,1488 |
| TapType | set | Forced, set or sequence | Original host, shared properties, total power, H1373 |
| Unattach | ? | Yes/no or set | H1493 |
| UntapType | set | Set | H1471 |

[C] The frame lacks a general representation of computed cost parameters, original hosts, counter allocations, mana-shard balance, payment provenance and conditional eligibility. Hidden-zone selections also require disclosure rules. A yes/no without the amount can hide the decision itself. `contract.ask_row:119–125` hardcodes one form and entity/symbol identities for any procedure’s cost step.

**Replace 11–12 and 17 [I]** “Record adjusted cost occurrences, their actual order, parameters, chooser and typed substeps. Validate against the evolving state. Represent every bounded number exactly, using subdivision where necessary. Preserve out-of-range teacher answers as unrepresented. Record the fixed-order restriction and support an explicit ordering procedure.”

[C] **Natural Order**, two available lands, Lys Alana Dignitary and another green Elf, no Elf in the graveyard. Sacrifice the other Elf first and the Dignitary can make `{G}{G}`. Default mana order 0 precedes sacrifice 15. Full control allows reversal. `O-168` already names this board. [I] Fixed order is a genuine policy restriction.

## 5. Targets and combat

**Replace 18 [I]** “Record announcements, targeting-node occurrence, actual chooser, existing targets and applicable predicates. Use a set only for exchangeable picks. Otherwise ask legal successive picks with stopping rules, validate the entire targeting chain, and retry the affected prefix. Record division totals and allocations, and explicit keep/change outcomes.”

| Case | [R/C] Why the proposed set loses information |
|---|---|
| Announced count | `PlaySpellAbility:679,742–790` announces before targeting. Aether Tide’s X fixes its count. Ordinary variable counts need no invented announcement. |
| Other chooser | Arena’s activator selects an opponent who chooses their own creature. `SpellAbility:2173–2189`. |
| Multiple nodes | Seeds of Strength permits the same creature across three nodes. Enforce uniqueness where specified. Must-target checks can span nodes. |
| Conditional picks | Controller, type, power and mana-value restrictions evolve. All-N forced sets and `sources.py:101` sorting destroy meaningful order. |
| Division | Lathiel’s `DividedUpTo` asks the total even with one target. Reserve positive amounts for remaining recipients. |
| Retargets and copies | `PlayerControllerHuman:2755` unwraps, applies a predicate, preserves count, permits keeping old targets and reassigns existing division values. `setupNewTargets` walks nodes. |
| Stack and hidden zones | Distinguish targetable abilities from cards on the stack. Show hidden identities and positions only when authorized. Generic `V2Asks` disclosure is too broad. |

[C] Served-a has 3,906 observations with multiple stack entries. In 551, entries coincide after removing `si` and `lbl`, including Purphoros in game 8, ask 159. `V2Snap:163–190` drops ability-valued targets. The stack iterates top first. `encode.py:345` keeps the first occurrence by host.

**Replace 8–9 [I]** “Use bottom-relative position within a snapshot and a game-local occurrence identity across snapshots. Preserve typed target references. Remove worker identities from all serialized fields and canonicalize unordered data.”

[R] “The frame holds no engine object id” is not accomplished by dropping `eng` and `si`. `V2Snap` still writes `Card.getId()` as `e`, and labels contain IDs.

**Replace 19 [I]** “Represent assigning player, recipients, assignment override, deferral, prior assigned damage and conditional lethal requirements.”

[C] Five trample damage against two 2/2s allows one to the defender. A subsequent free split of 4/0 is illegal. Positive defender damage requires lethal on both. `Combat:790,921–944` also supports blocker assignment and deferral.

## 6. Information boundary

| Field | [I] Safe rule | [C] Existing swap catches a wrong value? |
|---|---|---|
| `need` | Only the payer’s authorized cost information, without hidden provenance | No |
| `at` | Public order, without hidden host identity | No for position |
| `f.n` | Publicly derivable equivalence class | No |
| `ph` | Public phased status, preserve face-down secrecy | No |
| `cdmg` | Stable registered owner and commander ordinal, independent of current location | No. V4 even skips affected seats in some games. |

[R] `remake` perturbs records after the writer has computed their fields. [I] Replace 6–7 with the rules above. Test all five using paired engine states differing only in private information, compare writer output through encoded tensors, and add positive controls.

[C] 22,360 served-a decisions contain library entities invisible to the asked seat. `SeatView.obs` retains placeholders. [I] Investigate whether their number reveals another seat’s tracked knowledge. The swap preserves that number.

## 7. What the proof establishes

[C] Independent frame counts, including void games where applicable.

| Measurement | Result |
|---|---:|
| Random seat-0 model answers | 21,875, or 91.1/game |
| Served-a seat-0 decisions | 55,659 |
| Model / forced / fault | 34,368 / 21,289 / 2 |
| Served-a model answers per game | 143.2 |
| Served-a stock mana / targets / announcements | 2,179 / 565 / 187 |
| Stock no-stack / simultaneous / trigger | 1,389 / 755 / 33 |
| `coverage:orderCosts` | 580 |
| Faults / inner / restart unanswered asks | 629 / 43 / 23 |
| Corresponding crash games | 55 / 12 / 23 |
| Faults arm end-counter faults / stamped rows | 15,967 / 16,134 |
| Inner arm end-counter faults / stamped rows | 554 / 534 |
| Served-a versus served-b raw equality excluding `ms` | 240/240 |
| Restart surviving games versus served-a, same comparison | 173/217 |
| Random versus replay, excluding `ms` | 0/240, then 240/240 excluding game header |

[C] Every game header has an empty pool identifier. The two served faults are `chooseBinary` unfit, games 104 and 150. Faults game 26, Everflowing Chalice, records a bounded answer of 1 at 443 despite the out-of-range counter, then writes undo while retaining disclosure. Random game 0 records an undone Contagion attempt following `CountersPutAi:886` arithmetic failure. These are real baseline defects or limitations.

### Amend the bar [I]

| What could pass incorrectly [R/C] | Cheapest independent check [I] |
|---|---|
| `v2_frame_check.py:771–778` prints self-test failures without failing the command. Fewer than six games skip it. | Require executed mutants, clean baseline and nonzero exit for every survivor. |
| `check_frame` accepted deletion of a commit and alteration of its seat in game 12 in memory. | Mutate every mark, parent, attempt, terminal outcome and absent answer. |
| `b1_wire_report.level` removes checkpoint and commit and reserializes headers. Restart uses `--ignore ids`. | Stream raw bytes, remove only the wall-time token. Verify the full seed manifest separately. |
| `cmd_faults` skips void games and accepts aggregate lower bounds with unrepresented exceptions. | Join injection, original decision, fault and fallback by identity, including void prefixes. |
| Zero `stock:` can hide AI work behind installed controllers, coverage, probes and faults. | Independently trace actual dispatch and assert positive model traffic per new surface. |
| The old proof trains on 24 heuristic games lacking new labels. `serve.py` can reject unfit tasks. | Use a proof checkpoint exercising every new task. Keep teacher fidelity as a separate Build 1.6 test. |
| Both undo arms can agree while hiding the same legal continuation. | Force a nested failure then require a different successful continuation. Include Mundungu, snow, filter mana and newly disclosed information. |
| Flags-off equality exercises little of the new behavior. Hand cases can use their own implementation as oracle. | Assert independent expected choices, costs, remaining resources, stack, knowledge and outcome. Include every branch above, both settings and malformed inputs. |

**Replace 23–24 [I]** “Bind hello to the loaded checkpoint’s verified digest. A close acknowledges the validated contiguous tail and end record for that game. Count missing, late, duplicate and wrong-count replies separately. Preserve the worker’s complete game on close failure.”

[R] `serve.py:163` currently discards the tail. `V2Wire:220–233` exempts `record` from count matching and validates picks without equivalent sampling-metadata validation.

## 8. Corrections and earlier reviews

| Quoted statement [R] | Correction [R/C] |
|---|---|
| “One class builds every ask, and who answers is the only difference between the two controllers.” | The recorder can append a closed or unlisted heuristic pick, synthesize extra plays and infer failure from a change in `hasFailedToCast`. |
| “The stock answer is applied once and the row is stamped `fault` with the reason.” | Some original asks have no return. A replacement declaration can stamp several rows. |
| “Such a game is played whole on the heuristic’s answers and is not void.” | A midgame `record` preserves the preceding model answers. Subsequent forced decisions remain forced. |
| “a seat that is refused 999 times without passing ends the game as a loop.” | `V2Controller:318,445` checks `streak > 999` before the next ask, allowing attempt 1,000. |
| “The hidden-card tracker’s five open faults” | The registry still lists five. `V2Bus.shownOnStack` now addresses the hand/library activation case. Re-test before counting it as outstanding. |

[R] I read the earlier reviews after recording my findings. I agree with the December 16 interface reviews on occurrence identity, conditional choices and disclosure, and with Opus on trigger routing, cost ordering and the limits of the undo and wire instruments.

[C] My principal difference with the sixth payability review is the restricted-mana filter counterexample. Its final round found no further board. I also find that call IDs alone leave nested outcomes ambiguous, and that the present proof misses ordinary completed games with unanswered asks.

[I] **First build the procedure and restoration contract, then payment and targeting, then collect the proof games.** The existing priority undo remains useful. Its evidence does not extend automatically to resolution, nested payment or the completeness of the legal choices.