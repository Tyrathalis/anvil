# GPT review, 2026-12-20 (08:47): interface version 6's design and bar, before it is built

**Doc status:** record · an independent review by GPT-6.3 Astra (through `codex exec` in a read-only sandbox: it ran read-only commands and wrote nothing), with the launching session's check of its findings on top. The user asked on 12-20 to try Astra again on a narrower scope after its provider's filter stopped two reviews of version 5 as built. Astra's report follows unedited below the rule.

## How it ran

Astra ran from 08:32 to 08:47 (15 minutes, by the launching shell's clock) at Anvil `1f21a83` and the fork's pin `688e79349e`, exit 0. The brief (`data/runs/gpt-2026-12-20-v6-design/brief.md`) differs from the two that were stopped in three ways. It opens with a paragraph that says the project trains a network to play a card game and gives the game meaning of "hidden", "swap test", "refusal", "undo" and "wire". It reviews a design, not a build, the form of the 12-19 review that ran cleanly. It keeps Astra from the proof scripts, the transport and server code, the run directories whose names hold "inject", the error arms and the earlier reviews. Which of the three let it run is not known.

## What was checked here

Its verdict is to revise points 1 to 4, 7, 9 and 12 and amend 5, 6, 8 and 11 before building. The checks below were made by this session against the code at the pin and the two runs Astra read.

| § | Astra's finding | Checked here |
|---|---|---|
| 2 | A seat's view keeps a hidden entity for each library card another seat can place (`V2Know.knownLibrary`, `SeatView.obs`), and the encoder makes each a token | **Recomputed, exact.** Served arm: 221 games, 32,541 observations, 58,050 entities (57,744 of the other seat's library, 306 of the seat's own). Recorded arm: 226, 28,684, 46,737. The first instance in each is public knowledge in the game (a Swamp put at the bottom of a library at its third ask, the mulligan's bottom; two Islands on top). The count is largely derivable from public play, but the seat's input holds the other seat's state of knowledge, which the swap test cannot vary. Astra raised it 12-19 at 22,360 asks, and it was passed to the Python build and never checked. Entered as `O-194` |
| 1 | The cast event's ability key is written for a face-down spell (`V2Bus` 253-265), a road point 4 misses | **Confirmed in the code:** `V2Bus` appends `ak` for any `SpellAbilityView` with no guard on the host's visibility |
| 1 | A face-down permanent's public characteristics are more than power and toughness (ward from disguise and cloak, a type set by an effect) | **Agrees with rules 708.2.** The roads through copies, face-down exile, foretell, hideaway and manifest's mixing are not checked here; they are taken as the list of fork tests |
| 1 | No face-down cast in either run; 720 and 495 hidden face-down creatures, all 2/2; 1,895 and 1,922 hidden exile appearances | **Not recomputed.** The 720 matches the Opus review |
| 3 | `V2Controller` records the last callback on a refused return, which is not where the failure is | **Not checked line by line.** Accepted as a point the build must settle: what a prefix is |
| 3 | Three refused prefixes has no basis in data and makes a card's availability depend on the quality of earlier answers | **For the user,** who ruled three 12-20 |
| 4 | 1,116 X announcements, 840 at `hi=99`, 838 undone | **Agrees with the Opus review** (838 of 839), the difference being Wizard's Rockets announced inside a Silas Renn cast that stood |
| 4 | The retained cut at 99 contradicts "it never hides an X that can be paid" | **Accepted.** The wording changes: a cut is a truncation, counted apart |
| 4 | The boards (Helm of Awakening, Piracy, Rosheen, Whir of Invention with Sky Diamonds, Logic Knot, Chord of Calling, Beseech the Queen) | **Not checked.** Taken as the bound's fork tests |
| 5 | `chooseOptionalCosts` has disposition `removed` in the catalogue, so making it an ask is a row, a task and an identity, not a comment | **Confirmed** (`callbacks.yaml` line 77) |
| 5 | A cap scores 0 for both seats (`anvil/outcome.py`) | **Confirmed** (`outcome.py` 114-118). A cap made by the heuristic's own payability probes is a property of the controller |
| 6 | Version 5's frames need a marker for an attempt that failed inside an action that stood (Wizard's Rockets inside Silas Renn) | **Not recomputed.** Accepted in principle; entered as `O-195` |
| 7 | `O-162`: the fork's `UNENUMERATED` holds `orderCosts`, which the catalogue calls a procedure | **Confirmed** (`V2Controller` 271-275) |
| 7 | `O-166`: no `number_outside` and every damage ask carries its form, step and subject | **Agrees with this session's check** of the same runs (0 outside; 64 and 20 damage asks with `lo` and `hi`) |
| 9 | Ten corrections of the version 6 section's wording | **Accepted** where checked: the 2-brid part (an off-colour unit pays one of two generic units), ward is public, the cut at 99, point 8 is more than comments |

---

# Independent review of interface version 6

**Verdict — revise before building.** [I] I would retain the scope and the single pin move, but replace points 1–4, 7, 9 and 12, and amend 5, 6, 8 and 11. The present design permits a successful proof chain with hidden information in the input, payable choices missing from the menu, and refused answers in training.

[R] I checked Anvil `1f21a83` and Forge `688e79349e`. [C] I streamed both specified runs, 240 games each, and checked the precon manifest against the fork's card scripts. No games were played or files changed. Point 10 is excluded throughout.

**Evidence key:** [R] read in code, contract, rules or records. [C] recomputed or derived. [I] inference, recommendation or proposed replacement wording.

## 1. The observation contract needs more than point 4

### Replace point 4

> [I] Separate the public object, its public characteristics and its private identity. Apply that separation to every observation, option, reference, event and derived ability key, including copies. Preserve public distinctions and permitted knowledge through moves. Break links when cards are secretly mixed.

[R] `V2Know` distinguishes tracking a card from knowing its face. The proposed `see` guard does not consistently represent that distinction. `SeatView._ref` replaces an unseen reference wholesale with `{"hid":1}`. Applied to a stack entry, that loses the public object, controller and targets. `encode.py` also expects the stack entry's `e` and `c`.

[R] The following paths require an audit or a change.

| Road | Finding | Precon witnesses |
|---|---|---|
| Stack | [R] `V2Snap:171–178` writes the private `ak`. `AbilityKey.canon:91–155` incorporates host, original host, keyword, parameters and description. | [C] 29 Morph, 8 Megamorph, 6 Disguise cards. Examples include Willbender, Den Protector and Nervous Gardener. |
| History | [R] `V2Bus:253–265` puts the same key on `SpellAbilityCast.sa`. `V2Know.ref` guards tracking, then appends the key. `events.yaml` retains this event in history. Point 4 misses it. | [C] All 43 casts. |
| Trigger and choice | [R] `V2Opt.causeRefs:286–308`, `build`, `trait`, `V2Asks.about` and `V2Frame:454–462` can write keys independently of whether the host's face is known. Guard occurrence, permission, cost and subject references too. | [I] Beast Whisperer, Ugin's Mastery, Kadena, Trail of Mystery, Panoptic Projektor. |
| Copies | [R] `CardFactory:81–158,519–522` and `CopyPermanentEffect:290–317` construct copies from the original paper card. A face-down object's copied characteristics become the original state of a potentially face-up copy. `V2Know.nameOf:284` prefers the paper name. A spell copy also retains the keyword while clearing `castFaceDown`. | [I] Lithoform Engine, Nalfeshnee, Rite of Replication, Mirrorpool, Vesuvan Shapeshifter. |
| Battlefield | [R] `V2Snap:284–313` writes net P/T but no general current type or ability description. `CARD_KNOWN` hides P/T. | [C] Secret Plans, Veiled Ascension, Ixidron, Cyber Conversion, Missy, Cybership, Death in Heaven, The Cyber-Controller, Yedora. |
| Face-down exile | [R] `V2Know.poll` retains acquired knowledge. `PlayEffect:250–265` temporarily turns the card face up before an optional confirmation, then can turn it down again. [I] A snapshot in between can permanently disclose it. | [C] 26 Foretell and 7 Hideaway scripts, plus Gonti, Siphon Insight, Thief of Sanity, Shared Fate, Wall of Mourning and Ethereal Valkyrie. |
| Secret mixing | [R] `V2Know.moved:672–680` retains a known public-to-public link. `ManifestBaseEffect` shuffles its candidate collection. [I] The tracker needs an explicit loss of correspondence. | [C] Ghastly Conscription, Jeskai Infiltrator. |
| Names and counts | [R] Paper names also feed event references and `most`, `placed`, `rest`. An erroneous disclosure can survive after the card disappears. Option membership, merged multiplicity and ability hashes can disclose distinctions without a name. | [I] Exercise copies, hidden exile permissions, Scroll of Fate, Thieving Amalgam and repeated sightings of basic lands. |

[R] `lbl` and the raw ability dictionary are already omitted by the normal seat reader. Their presence in a full frame is distinguishable from an input disclosure.

**Public P/T is correct.** [R] The public characteristics are those established by the face-down effect and subsequent continuous effects. Include type, subtype, colour, mana cost or its absence, abilities, modifiers, counters, attachments, damage, status, control, ownership and the distinguishable history of the objects. Disguise and cloak confer public ward `{2}`. A face-down Yedora permanent can be a Forest. A common anonymous 2/2 representation loses both distinctions. [Comprehensive Rules 707–708](https://media.wizards.com/2026/downloads/MagicCompRules%2020260417.pdf#page=203) and [Wizards' disguise ruling](https://magic.wizards.com/en/news/feature/murders-at-karlov-manor-release-notes).

[C] The served arm contains 720 hidden battlefield appearances, all 2/2, and 1,895 hidden exile appearances. The recorded arm contains 495 and 1,922 respectively. Neither supplies a face-down stack example.

## 2. Point 9 misses a live input disclosure

### Replace point 9

> [I] Redraw hidden identities, references, private observations and their cardinalities. Compare the actual encoded input. Independently check the writer's visibility and placement decisions against an engine-side disclosure and movement trace.

[R] `V2Know.knownLibrary:872–880` emits library cards known to **any** seat. `SeatView.obs:927–956` gives the other seat a hidden entity for each. `encode.py:418–421` makes each a token. The count tells the player how many cards the opponent has placed in a library. The library's public size is already supplied.

| [C] Opponent-only library knowledge retained in the asking seat's observation | Served | Recorded |
|---|---:|---:|
| Games affected | 221 | 226 |
| Observations affected | 32,541 | 28,684 |
| Extra hidden entities | 58,050 | 46,737 |

[C] Served game 0, ask 3, already has one such token for the opponent's Swamp at position 92.

[I] Delete these entities from the seat view. The cheapest adversarial remake deletes them while preserving library size and the reader's own knowledge. Changing `sg`, names and places leaves their count intact.

[R] `remake` also preserves hidden choice structure and scalar values, and trusts unguarded keys, public aliases, option membership, the seat's own `rest` and the writer's visibility decisions. `seat_input` compares asks and history through `SeatView`; it never compares encoded pending answers.

[I] Add paired engine scenarios with exchanged private faces, including the same public face-down characteristics. Mutate hidden choice values, lengths and aliases separately. Include a positive test that public ward and P/T changes **do** change the input.

[R] `Shown` has no position field, `CardChangeZone` has no insertion index, and `ZoneReordered` has no permutation. A checker cannot reconstruct every initial placement or subsequent order from these events. Add checking-only placement evidence, or explicitly restrict the frame rule to provable transitions and independently test the rest.

## 3. Refusal closure needs a decision rule and a representation

### Replace point 1

> [I] Within one unchanged priority opportunity, exclude the failed continuation at the deepest seat decision for which failure is established. Retain the option while a different continuation remains possible. Record the failed step, applied choices and exclusion. Clear exclusions on a standing action, pass or changed state. Count exhausted continuations separately from a retry budget.

[R] `V2Controller:546–615` records the last callback on a false return. This is not a failure location. The controller also restores the answerer's state. An unchanged menu and a deterministic answerer can repeat indefinitely.

| Answer | [I] Required definition |
|---|---|
| X and other announcements | Key by announcement name, occurrence and value. Excluding an interior X creates a hole that `lo,hi` cannot express. |
| Modes | Preserve repetitions and any consequential order. Include optional costs and alternative ways. |
| Convoke, improvise, delve | Identify the set and actual payment assignment. A card selected but never tapped is different from one applied. |
| Targets | Include node, stack place, ordered dependencies, divisions and changed targets. A local `redo` discards only its own attempt. |
| Cost parts | Include part occurrence, owner, selections, amounts and reduction order. A failure after a choice can require changing that very choice. |
| Mana | Include activation variant, nested costs, colour, floating unit and life. A failed activation can be followed by successful payment within the same action. |

[R] `V2Frame.att` is already a seat's consecutive action-attempt count. It cannot identify which option or prefix failed. `open_picks` supports cardinality and a budget, without general prefix exclusions.

### What would reopen

[C] I grouped seat 0 decisions by `act`, joined returns by `s`, excluded calls closed by `redo`, and counted non-forced inner model choices. The first alternative count uses the four categories explicitly listed in point 1. The second includes every such inner decision.

| [C] Recorded refusal after | Undone | Named alternatives | All alternatives |
|---|---:|---:|---:|
| `payManaCost` | 3,147 | 1,895 | 1,923 |
| `chooseTargetsFor` | 781 | 416 | 416 |
| `CostExile` | 79 | 79 | 79 |
| `CostPartMana` | 70 | 15 | 59 |
| `chooseColor` | 43 | 10 | 43 |
| `chooseColorAllowColorless` | 12 | 4 | 12 |
| `getCostDecisionMaker` | 6 | 0 | 0 |
| `CostSacrifice` | 2 | 0 | 1 |
| `CostExert` | 1 | 1 | 1 |
| **Total** | **4,141** | **2,420** | **2,534** |

[C] Excluding every answer of the last named callback instead gives 2,518. These are alternative-prefix candidates before tighter bounds. The actual reoffers and successful continuations cannot be recovered from version 5. Of 3,147 `payManaCost` undos, 3,124 have no source ask at all.

**Three has no empirical justification.** [I] Three bad targets can hide a fourth winning one. The cap makes a card's availability depend on the quality of earlier answers and rewards learning which cards are dangerous to explore. Exhaust genuinely finite alternatives. If runtime needs a budget, denote it as truncation, record the remaining alternatives, exclude affected decisions from ordinary labels and measure the loss against larger budgets.

## 4. The bounds need a soundness specification

### Replace points 2 and 3

> [I] Exclude a value, set pick or stop only when every completion consistent with the current choices is impossible under a conservative bound. Include all applicable effects and payment alternatives. Unknown means open. Record the adjusted need, bound result, reason and any independent truncation. Recompute after each consequential pick.

[R] `V2Check.unread:1139–1235` deliberately declines the very keyword cases point 3 proposes to solve. `V2Pay.convoke:527–570` asks the whole set before assigning colours. Delve receives a generic amount and graveyard, without the spell or complete cost. [I] These call sites need more context.

| [C/I] Board to put in the fork tests | Required result |
|---|---|
| Opponent controls Helm of Awakening. One Forest, Stonecoil Serpent. | X=2 remains open. Opponent's Heartbeat of Spring similarly doubles a land's contribution. Opponent's Thalia instead increases a noncreature cost. |
| March of Otherworldly Light, one Plains, one other white card, suitable target. | X=2 is payable. Bound `Exiled` before X. Recalculate after the announcement. |
| Fireball with one or several targets. Tasigur from command, hand or airbend exile. | Respect increases, commander tax and replacement costs separately. |
| Piracy resolved. Opponent has an untapped Island. Cast Stonecoil Serpent. | X=1 is payable from that Island. `V2Pay.abilities` includes alternative activations from `GameActionUtil:300`; `V2Check.board:263` enumerates base abilities only. |
| Rosheen Meanderer, Wizard's Rockets, Azorius Chancery and Mystic Gate, individually. | Count restricted X mana, permit filtering through Rockets, distinguish fixed WU from a choice of colours, and charge the filter activation. Dropping Rockets can remove a necessary colour. |
| Whir of Invention X=2, two Islands, two untapped Sky Diamonds and two nonmana artifacts. | Either Diamond can be improvised with a nonmana artifact. Both Diamonds together strand UUU. A flat list and minimum/maximum cannot express this. |
| Logic Knot, UU and two graveyard cards. Chord of Calling with three untapped green creatures. | Delve permits X=2, and convoke permits X=0 even with no lands. Account for summoning sickness correctly. |
| Snow-Covered Forest plus Forest against synthetic `{S}{G}`. Beseech the Queen with black and nonblack mana. | Model snow provenance and the engine's allocation. Each 2-brid symbol takes one matching unit **or two generic units**. |
| 100 available mana, Stonecoil Serpent, with an unread effect present. | X=100 is payable. The surviving span cut contradicts the unconditional soundness claim. |

### Recomputed sizing

[C] There were **1,116 X announcements**, including 840 with `hi=99`. Of those 840, 838 belonged to undone actions. One successful Chord announced 2. The other was Wizard's Rockets announcing 68 inside a successful Silas Renn cast, served game 31, ask 311. The Rockets activation failed and the payment continued.

[C] Since version 6 specifies no executable bound, these are reproducible **count-only estimates**, not predictions of its implementation. I counted floating mana and untapped potential sources, credited multi-output sources, allowed extra capacity on uncertain production boards, ignored colour restrictions, credited possible keyword reductions, and enumerated the offered subsets. For March I limited its declared reduction by hand size. I used the actual casting zone for Tasigur.

| [C] High-range X asks | Announced | Announcements above estimate |
|---|---:|---:|
| Logic Knot | 297 | 285 |
| March of Otherworldly Light | 276 | 256 |
| Chord of Calling | 216 | 214 |
| Whir of Invention | 24 | 24 |
| Wizard's Rockets | 23 | 23 |
| Finale of Devastation | 4 | 3 |
| **Total** | **840** | **805** |

[C] No removed announcement completed its own action or activation successfully. In 71 removed March cases mana was paid before the additional exile cost failed. Of 276 March announcements, 264 declared more exiles than cards in hand.

| [C] Set mechanism | Asks | Candidate cards removed / offered | Whole subsets removed / offered | Chosen subsets removed |
|---|---:|---:|---:|---:|
| Waterbend | 384 | 609 / 746 | 1,773 / 2,468 | 360 |
| Delve | 222 | 632 / 1,055 | 18,225 / 52,065 | 201 |
| Improvise | 37 | 46 / 58 | 115 / 149 | 33 |
| Convoke | 14 | 25 / 25 | 126 / 126 | 14 |
| **Total** | **657** | **1,312 / 1,884** | **20,239 / 54,808** | **608** |

[C] None of the 26 committed set answers was removed. The estimates overlap the X changes. An incorrect assumption that every Tasigur cast bears commander tax removes two successful answers in game 23, asks 492 and 845.

[I] **Waterbend must be named explicitly.** It accounts for most of the set asks.

## 5. Other fork changes

| Point | Replacement or amendment |
|---|---|
| **5** | [I] Ask each applicable optional-cost combination on every real cast outside priority, preserving variant identity and no-cost choice. Keep probes separate. [R] `getAbilityToPlay` already asks alternative additional costs. Splice, optional mana conversion and optional reduction still reach `V2Base` stock methods. Test Everdream, North Star and the `CostAdjustment:483` branch. Assist also delegates through coverage callbacks. |
| **6** | [I] Apply effects by applicability to the payer, spell and zone, regardless of controller. Carry snow, restriction and conversion information through filtering and pool spending. Intersect reflected choices with actual producible, usable and still viable types, including colourless. Keep early termination conditional on proven impossibility, including available life. Preserve a representable fallback announcement. |
| **7** | [I] Keep stock parity for recorded games, separately identify probe-induced caps, and exclude them from ordinary outcome supervision. Use a progress-aware watchdog for genuine decision loops. [R] `Census:132–154` compares method, player and scalar arguments in one game-wide streak. A count of method names alone differs. |
| **8** | [I] Change the catalogue, schema, decoder, fixtures, checker and version/hash together. `chooseOptionalCosts` currently has disposition `removed`. Making it an ask requires an actual row, identity and task. |

[R] `anvil/outcome.py:114–120` gives a cap **zero to both seats**, despite Forge ending it as a draw. [C] Recorded game 98 ended in a win on turn 29 after 913 grants and 3,315 convoke probes. The frame cannot establish the consecutive probe streak. [I] A learner can avoid earlier choices correlated with a cap, or reach one when losing to deny the opponent reward. A probe cap teaches a property of the controller.

## 6. Build 2 needs action outcomes before the pin moves

### Replace points 11 and 12

> [I] Give each descendant the latest applicable payment need and source context. Record whether each action, call and attempted activation was applied, superseded, partially applied or abandoned. Construct training trajectories from those outcomes before assigning losses, ratios or returns.

[C] The served seat had 927 nested colour asks, 710 forced, 37 nested payment asks, nine nested announcements and five nested cost decisions. Five colour asks were grandchildren. Convoke and delve are asked before the source payment and need their own cost context.

[R] `store._pending` drops `need` and joins by action or exact call. `sources.game_record` skips answerless rows before making decisions. `vtrace` still propagates values through non-acting positions.

[I] Follow the ancestor chain, distinguish inner from outer need, and provide a failure/result marker for attempts within committed actions. The Rockets example proves action flags alone insufficient. Preserve legitimate knowledge, rollback events and payments already applied at resolution. Separate invalidated decisions from environment transitions. Remove invalidated rows from imitation, policy, value, advantage and importance-ratio calculations. Count faults before dropping answerless rows, report fallback and handover exposure, and declare an outcome eligibility rule.

[C] The 4,141 undone actions contain **7,427 model answers** including priority. The recorded run contains 16 rollbacks. The served run contains 103 refused-call marks but only one `dead_end` mark against six `pay_rest_stock` counts. The distinction matters.

## 7. Items left outside the scope

| Item | [I] Decision | Basis |
|---|---|---|
| O-162 | Include catalogue consistency now. Review decision-changing `isAI()` branches before training. | [C] Fork `UNENUMERATED` has 19 names, YAML has 18. The extra name is `orderCosts`. |
| O-166 | Include number truncation and damage verification. Retain the declared cost-order setting. | [C] No `number_outside` counts. All 20 served and 64 recorded damage asks have number form, `amount` and a subject. [R] The 99-span cut remains. |
| O-167 | Empty bands can wait behind a regression test. | [I] Compare refused-then-correct declarations with clean ones, including later ordering and observation. No demonstrated contract change. |
| O-168 | Include soundness guards. Exact enumeration can wait. | [R] More than four optional costs collapse to none/all. Reduction order and newly enabled sources can change legality. Natural Order normally pays mana before sacrifice at this pin, so the Dignitary example requires a different order. |
| O-185 | Include reached choices and any missing representation now. | [C] 13 stock name choices and three pile choices. [R] Naming reads hidden cards. Require blind fallback and visible pile membership. Defer genuinely unreached choices only with a tripwire. |
| O-186 | Include explicitly under point 2. | [C] 23 X-source cases, including nine nested activations. |
| O-187 | Include the independent payment judge now. | [R] `V2Controller.trial:710–748` enters probe mode. A heuristic failure cannot validate a closure. |

## 8. Replacement bar

| Existing line | What can pass incorrectly | Cheapest independent check and readiness |
|---|---|---|
| All v5 lines and parity | [I] Both arms reproduce the same defect. A revised checker approves its own writer. | [I] Retain frozen v5 controls, independent expected decisions and selected old failures. Explicitly compare game 98 and cap reason. Requires new fork for parity. |
| Closure | [I] A retry repeats the identical failed path, or an empty-prefix option closes immediately despite the three-prefix rule. | [I] Script distinct and repeated failures, interior X exclusions, pass/reset and a fourth payable continuation. Check exact menus and attempt counts. Needs new fixtures. |
| Bounds | [I] “No announced X … is above the bound's top” follows from answering inside the emitted range. A top of zero passes. An optimistic bound cannot guarantee no stranded set. | [I] Enumerate tiny boards independently with actual payment, require every payable continuation present and every proven impossibility excluded. Include selected paid v5 witnesses and O-187. Frame sizing available now. |
| Face down | [I] Absence of keyword text passes with an identifying hash or missing public ward. | [I] Paired hidden-face swaps through cast, trigger, copy, exile, mixing and reveal. Require positive public differences. [C] `pc-033` and `pc-117` are available outside holdout. A qualifying v6 frame must be generated. |
| Loop cap | [I] All three controllers cap a harmless finite computation. | [I] Test 255/256 callbacks, changed arguments, interleaving, probe-only and actual no-progress loops. Compare resulting outcome classification. |
| Instruments | [I] The fixture supplies the only failing mutation. Missing `par` passes. | [R] Current self-test retains six games plus fixture. [I] Require a real witness per applicable mutation, separately report fixture-only coverage. Library-count mutation runs now. |
| Flags off | [I] Baseline identity establishes compatibility alone. | [I] Keep both baseline comparisons. Require raw results and default settings. New fork needed. |
| Read-only metrics | [I] Severe regressions remain admissible. | [I] Bar false closures and unrepresented applied choices. Report attempted, completed and truncated actions separately. [C] Current broad payment share is 7,104/77,647, or 9.15%. |
| Missing lines | [I] Points 5, parts of 6, 8, 11 and 12 can fail unobserved. | [I] Require actual effect-cast, announcement-fallback, floating/life, reflected-colour, schema and nested-outcome fixtures. Test training exclusion by changing discarded answers and checking unchanged eligible targets. |
| Independent review | [I] Reviewer sees only implementation-generated verdicts. | [I] Supply raw frames, independently specified witnesses and per-case failures. Retain whole-chain rerun. |

## 9. Specific corrections to the wording

| [R] Quoted design text | Correction |
|---|---|
| “The same option with another prefix stays open, and its next ask carries `att`.” | [R] `att` already exists and counts action attempts. [I] State how the prohibited continuation is represented and enforced. |
| “it never hides an X that can be paid.” | [C] The retained finite cut violates this. Declare truncations separately or provide a wider representation. |
| “A set ask's least and most follow from it.” | [C] Cardinalities cannot express the Whir example. |
| “no keyword, no turn-up cost” | [R] Ward is public. Hide the private keyword definition and cost while retaining public characteristics. |
| “a cascade, discover or play-effect cast with kicker, buyback or spree” | [R] Spree uses `CharmEffect.makeChoices` and `CostAdjustment` mode costs. Great Train Heist and Requisition Raid exercise that path. |
| “a board's `wild` flag reads only the seat's own sources” | [C] Opposing global effects and permitted opposing sources matter. |
| “a 2-brid part counts an off-colour unit as two” | [R] An off-colour unit contributes one of two required generic units. |
| “a reduction is read only in the zone it works from (Cemetery Prowler)” | [R] `board` and `CostAdjustment` already check zones. The host's `unread` scan can unnecessarily disable the bound. Correct the stated defect. |
| “Three comments say what the code does” | [R] Point 5 changes catalogue semantics. It requires more than a comment. |
| “The swap redraws everything a seat may not see” | [C] The proposed mutations leave private library cardinality and writer-derived disclosures intact. |

**[I] Pin recommendation:** settle the public/private representation, prefix masks, payment outcomes and independent soundness tests first. Those are the changes most expensive to discover after the frame contract and training corpus have frozen.