# GPT review, 2026-12-23 (07:33): interface version 6 as frozen, before the teacher's labels

**Doc status:** record · an independent review by GPT-6.3 Astra (through `codex exec` in a read-only sandbox: it ran read-only commands and wrote nothing), with the launching session's check of its findings on top. The user asked for it on 12-23, after the pin moved to version 6, to have viewpoints from outside before the work goes on. Astra's report follows unedited below the rule. Neon was given the same version with other questions; its account's limit ended that run at 07:47, and it is filed apart.

## How it ran

Astra ran from 07:18 to 07:33 by the launching shell's clock, at Anvil `1b00e8a` and the fork's pin `5825f70ebc`, exit 0. It read all 504 games of three runs of the proof chain `v6s` and ran no games, tests or builds. The brief, its log and the checkers' reports are in `data/runs/gpt-2026-12-23-v6-frozen/`.

## What was checked here

**Its verdict is to hold the teacher's labels for one more revision of the format, and the checks agree.** Two Opus checkers tested every claim against the code and recounted the frames. `check-a.md` takes findings 1 to 4, 7 and the table of asks: 68 of 77 claims hold and 9 hold in part. `check-b.md` takes the rest: 61 of 72 hold, 10 hold in part and 1 is not settled. None is refuted. The launching session confirmed the combat answers, the mode's missing targets, the tokens and the mode budget itself. Every count is of exposure. Nothing here measures what a gap costs in play.

| Finding | Checked here | Where the fix is |
|---|---|---|
| Recorded combat shows its own answers (§4) | **Holds.** The answer is readable in 197 of 197 defender asks and 660 of 660 later block asks (210 of them are blocks). The served seat does not have it. A search of the whole run found two more roads: the kept cards' order in 58 of 66 scry and surveil order asks, and 5 of 6 zone orders after a sacrifice order | Fork for combat; Python for the pending orders |
| The stack does not show modes, their targets, X, divisions or what was paid (§1) | **Holds,** on the served seat too, where 137 of 137 modal choices that mention a target show none on the stack. It is wider than modes: the second target of a spell with two, and a kicked spell's target, are lost in about 6 casts a run | Format |
| Tokens carry no types, colours or keywords, and some are alike (§2) | **Holds.** 33,370 of the 34,777 asks counted hold a token whose name has no row in the card table. The existing fields leave 7 kinds of the precon pool's tokens alike, by abilities that are no keyword | Fork |
| Enchanted players, linked cards, goad and restricted mana are not in the view (§2) | **Holds.** Player Auras are 22 cards in 27 precon decks, not 19 in 24. No live-pool card goads | Format |
| Prompts lose their object (§3) | **Holds in part.** The recorded runs do carry the first player, since the toss winner plays first in all 240 games; in the served run the toss names the wrong seat in 55 of 240. The remaining cost reaches every colour ask inside a payment | Format, and the fork for the creature of a combat payment |
| The teacher's actions are incomplete and differ in timing (§5) | **Holds.** Most of it is Build 1's sixth item. New: that item names no test that the teacher's menu and view match the served ones. Nothing needs inferring about source order, since the events hold each activation. The Daze example was no choice | Fork |
| Some catalogue asks go to the stock player (§6) | **Holds.** The live pool reaches vote (3 cards), discard-unless and exert (1 card each). Eighteen catalogue asks are neither written nor counted on the recorded seat, so a coverage count of the corpus would pass wrongly | Fork; a format addition for votes and grouped choices |
| The mode budget is not written (§7) | **Holds.** The engine does not check it either (`CharmEffect:287`), so an illegal choice resolves. One card in one live deck, no precon. The decoder's dead end under a budget with an excluded answer is real | Fork, and Python for the dead end |
| Labels that measure procedure (§8) | **Holds.** The nested pairs are 266, not 132. The scry order the teacher gives is a random shuffle | Fork or Python |
| The trace advances on asks with one answer | **Holds.** 69.1% of the served seat's retained positions are such asks. It is the trace's weight and not a discount | Python, before outcome training |
| A name menu passes the encoder's limit on precons | **Holds.** 3,633 tokens for any creature and 6,864 for any card, against 2,048. Live name asks already take 1,881 to 1,947 | Python |

**Found by the checkers and not by Astra:** a run started with `--pairs-file` sets no `pool_format`, so a precon run started that way looks for its names list in the live pool's folder and goes on without it (`orchestrator.py`); and `target`, `divide`, `cost` and `zone_set` have no recorded label at all.

---

# Independent review of interface v6

**Verdict — Hold the teacher corpus.** [I] I would make one more interface revision before writing it. The strongest reasons are missing public information about spells on the stack, incomplete descriptions of permanents, and decisions whose recorded observation already contains their answer. The last is repairable in the fork alone.

I would keep the five answer forms, the event record, the separation of observation from seat view, and the action and call machinery. [I] The representation is close enough that a redesign would be expensive and unnecessary.

**Release conditions for the teacher**

1. [I] Extend the public observation and cast event with the information in findings 1–3.
2. [I] Repair the recorded combat and payment decisions, enforce mode budgets, and demonstrate that reconstructed teacher decisions have the same inputs and menus as served decisions.
3. [I] Settle which sets have meaningful order. Test the decoder's combined constraints.
4. [I] Prove the precon callbacks and the size of naming menus before committing to a recipe that depends on them.

### Scope and evidence

[R] I reviewed Anvil `1b00e8a` and Forge `5825f70ebc`. The three runs name `c0cfeea3ae` as their fork. [C] The intervening fork diff adds a test file only. I streamed all 504 games individually, inspected individual actions through the seat reader and encoder, and compared card scripts with both pool manifests and the precon holdout. I did not run games, builds or engine tests.

Throughout, **[R]** means read from code, frames or documents, **[C]** means recomputed or derived, and **[I]** means an inference or recommendation. **C**, **W** and **F** below denote the recorded, served and face-down runs respectively. References such as C4/103 mean game 4, ask 103. Java filenames are in the fork's Anvil package unless otherwise indicated.

## Findings, ordered by cost of discovering them late

### 1. The responding player cannot see what a modal spell is doing

**Format change. Rewrite the corpus.**

[R] `V2Snap.java:161–203` writes a stack entry's host, controller, ability key and the root instance's targets. It does not walk the selected subabilities. `contract/__init__.py:1055–58,1163–84` removes descriptive text. `events.yaml:37,75–77` excludes the mode event from history and treats target descriptions as text. The resulting history falls short of `v2-contracts.md:163`.

[C] C4/100–103 is decisive. Heartless Act selects destroy, then the opposing player chooses whether to spend Spell Pierce. The responding seat sees neither the selected mode nor the creature threatened. Removing counters from a different creature has the same structured spell representation.

[C] I matched 220 committed recorded modal choices to their subsequent top stack entry. In 141 the selected text mentioned a target and the entry had no `tgt`. There were 89 opposing response choices in that condition, 66 with a spell available. These are counts of the representation gap, not estimates of changed play.

[R] X, divided amounts, actual colours spent, and the cause of a trigger once stacked have analogous gaps. W12/518–526 announces X=3 and spends U,W,U,U on Prismatic Ending. At 526 the seat reader has zero pending answers and no structured X or expenditure on the spell.

[I] Write a public description of the instantiated ability, including its selected nodes, targets by node, divisions, announced values, relevant payment facts and trigger cause. Preserve it in cast history. Do not expose another player's private decision records.

### 2. Some different permanents have identical descriptions

**Format change for relationships. Existing characteristic fields suffice for ordinary tokens. Rewrite affected observations.**

[R] `V2Snap.java:296–315,368–385` writes types, colours and keywords when they differ from the intrinsic state. That assumes an intrinsic state can be recovered from the name. Tokens break this assumption.

[C] C0/585 has a 1/1 Insect Token without type, colour or keyword fields. Across C, 34,777 nontrivial asks contain a battlefield token with power and toughness but no type field. In 1,575 there is an undescribed 1/1 Insect Token. These are exposure counts.

[R] Compare `tokenscripts/g_1_1_insect.txt:1–6` with `g_1_1_insect_flying_deathtouch.txt:1–8`. Same name and size. One flies and has deathtouch. Scute Swarm and Hornet Queen produce these alternatives, including in held-out decks. Neither embedding table supplies the missing distinction.

Additional omissions matter once the history window rolls over.

| [R] Public fact missing | [C] Precon exposure, cards / decks | Evidence |
|---|---:|---|
| Player enchanted by an Aura | 19 / 24 | `V2Snap:310–313`, `Card.java:3900–05`, `curse_of_opulence.txt:4–6` |
| Card linked to an imprint permanent | 7 / 12 | `V2Snap:446–505`, `mimic_vat.txt:16` |
| Goad obligation and source | 64 / 54 | `bloodthirsty_blade.txt:6`, `V2Snap:264–346` |
| Restriction on floating mana of the same colour | 51 / 50 | `V2Snap:79–91`, `V2Pay:221`, `ancient_ziggurat.txt:5` |

[C] Counts use script matches and manifest membership, not observed activations. [I] Emit intrinsic token characteristics, typed attachment and linked-card relationships, public continuing obligations, and distinguish mana units whose spending rights differ. A one-cycle history cannot reliably reconstruct these.

### 3. Several prompts lose the object or condition being decided

**Format extension, preferably combined with findings 1–2.**

[R] `V2Asks:1053–1102,1450–53,1553–60` discards several callback arguments. `V2Controller:2176–85` receives the creature for a combat payment but does not pass it into the decision. `V2Asks:1251–65` collapses retargeting occurrences onto the object, falling back when an object occurs twice.

[C] None of C's 671 mulligan asks explicitly carries the first player in its globals. C0/1 and /2 have only shuffles, movements and the opening toss in their encoded history. The toss winner need not elect to play first, as W0/0 illustrates. Hand size and mulligan events help with depth.

[I] Add typed context where the ability and subject do not determine the question. Priorities are first player, affected object, payment terms, destination, and target node. Avoid feeding English prompts or raw logs. Frequency of the ambiguous cases beyond the examples is unmeasured.

### 4. Recorded combat gives away the answers

**Fork alone. Regenerate combat labels or reconstruct the pre-declaration observations before fitting.**

[C] A predictor that reads the subject's `atk` answers **197/197** recorded defender decisions correctly. Reading `blk`, with absence meaning no block, answers **660/660** later blocker decisions correctly. Of those, 210 make a block and 138 show a later blocker's assignment too.

[R] In C8/355–357 the second Kobold's observation shows all six assignments. I verified through `SeatReader` that the current block survives into the model's input. C0/469 similarly gives away the choice of attacking Grist.

[R] `V2Asks:1616–44,1736–50` takes the complete stock declaration first. Only the initial set or first blocker gets the saved observation. Later steps obtain the completed board through `V2Frame:537–39`. The served path adds declarations incrementally.

[I] Replay the stock declaration against the pre-declaration state one step at a time. Also compute block capacity from the rules, as the served path does at `V2Asks:1764`, instead of using the number actually chosen.

Build 3 would reward copying. Build 4 would inherit a policy expecting information unavailable at play time.

### 5. The reconstruction must reproduce decisions, including their timing

**Fork alone for most of this. Regenerate incomplete or differently timed teacher actions.**

[R] The missing reconstruction is acknowledged in `m14-plan.md:73,78` and `V2Recorder:52–60`. The following shows why recovering the final picks alone will be insufficient.

| [R,C] Complete recorded action | What the teacher record actually establishes |
|---|---|
| C2/85–88, Counterspell | Priority, two forced blue choices, then the counter on Strangleroot Geist. The Underground Sea activation and Sunken Ruins filtering are events. No source or target decision. |
| C2/453–454, Bone Shards | The priority variant specifies sacrifice. Hive pays black, Palazzo Archers is sacrificed, Hidetsugu and Kairi is targeted. Neither the sacrifice selection nor aiming has a menu. |
| C2/538–541, Cryptic Command | Bounce and draw are picked, four lands pay, no target decision appears. The recorded mode choice occurs after the card moves to the stack. |
| C2/566–567, Mind Twist | The target is visible on the stack. X is absent. A filter makes two mana using an earlier activation. |
| C10/574–575, Daze | The alternative-cost variant is present. Meticulous Archive returns to hand without a recorded choice among Islands. |

[C] C has 42,407 counted unwritten payment callbacks, zero source decisions and zero ordinary cost-part decisions. All 81 delve and 45 convoke/improvise asks lack `need` and have minimum zero. W has `need` on all 32 corresponding asks, 29 with positive minima. C has 146 in-action modal observations with the host on the stack. W has 145 with it in hand and none on the stack.

[R] `V2Asks:1483–98` even discards the stock mapping from convoking card to paid shard. `V2Pay:850–61,1251–99` constructs different menus.

[I] Require a replay that reproduces the served observation, candidate identities, remaining cost, applied answer and final action. Separate reconstructed choices, automatic procedure and unrecoverable answers in the statistics. Never infer a unique source order merely from the final tapped lands.

### 6. The catalogue promises decisions that still go to stock

**Fork implementations, with format additions for richer choices. Collect targeted examples before the precon rung.**

[R] `V2Base:170–72,222–30,317–19,443–45,512–14` delegates the following catalogue asks. `V2Controller:436–66,475–511` counts these as stock entries. The live proof's lack of traffic cannot establish completeness.

| [C] Script exposure | Precon cards / decks | Held-out decks |
|---|---:|---:|
| Vote | 24 / 16 | 1 |
| Discard unless a type | 5 / 13 | 3 |
| Dig multiple groups | 2 / 3 | 1 |
| Optional attack exert | 3 / 5 | 0 |
| Enlist | 1 / 1 | 0 |

[R] Examples include Truth or Consequences in `pc-103`, Thirst for Knowledge, Harper Recruiter, Combat Celebrant and Aradesh. Krark's Thumb and coin-flipping effects coexist in `pc-051`. `FlipCoinEffect.java:220` can request the result. Room state selection is separately classified as unenumerated.

[I] Voting particularly needs public prior votes, secrecy and the voter being represented. A group choice needs its group identity and cross-group restrictions. These need explicit support before claiming every decision is learned.

### 7. The fork does not enforce the mode budget

**Fork and Python, using existing format fields. Repair before generating or serving these actions.**

[C] C0/139, Season of Loss, offers five picks with repetition but no budget. Of 56 multisets accepted by the Python answer checker, **40 exceed the five-pawprint allowance**. The observed teacher chose a legal combination. C4/393 is another occurrence.

[R] `season_of_loss.txt:4–8` gives weights 1,2,3. `CharmAi.java:135–53` respects them. `V2Asks:1512–21`, `V2Ask:102–158` and `V2Frame:470–72` do not implement the budget already specified in `store.schema.json:1547–69`.

[C] There is a second problem awaiting that fix. Adding the correct budget and excluding `[1,2]` to this ask passes `check_ask`. After `[1]`, `open_picks` offers `2`. After `[1,2]` it permits neither stopping nor another pick. See `contract/__init__.py:305–331`.

[I] Test exclusions and budgets jointly against exhaustive legal completions. Otherwise outcome training can discover a profitable illegal action or a decoder dead end.

### 8. Some labels measure procedure or repeat another label

**Mostly Python alone for existing frames. Correct the recorder for future ones.**

| [C] Observation | Consequence and remedy [I] |
|---|---|
| All 240 starting-player answers select self. `PlayerControllerAi:1102`. | A constant prior. Report it separately from evidence of strategic agreement. |
| C0/277–278, Siphon Insight. 132 adjacent single/set pairs with identical menus and picks, 114 nontrivial. All 185 entity-set callbacks immediately follow a matching single-entity callback by ability. | `PlayerControllerAi:437–454` implements the set as repeated single calls. Suppress internal calls when the served seat receives the set. |
| 58 of 66 recorded scry/surveil order asks reproduce the kept cards in their pending pick order. C2/701 verified through the reader. | `V2Asks:1013–39` reuses the stock arrangement. Canonicalize the pending **membership** before asking for order. |
| 396 of 578 zone orders follow the supplied order. 35 order only same-named cards. 192 land selections have another option sharing the selected ability key. C0/87 offers two Swamps. | Measure equivalent answers separately. Avoid giving arbitrary permutations the weight of independent tactical mistakes. |
| C has two recorded `chooseCardName` labels and one unrepresentable answer. | `V2Recorder:557–78` uses stock. Exclude these from ordinary imitation and apply the planned blind teacher. |

[R] `sources.py:151–52` sorts every teacher set. `decode.py:132–38` scores sets without order. London tuck and opening activations execute in selected order (`LondonMulligan:29–31`, `GameAction:2611–20`). [C] Of 44 multi-card recorded tucks, two change order when sorted in view coordinates, including C34/10.

[I] Declare ordered subsets separately, or preserve their sequence consistently in Python and the fork. Keep ordinary set membership unordered. Build 4 needs the probability of the actual sampled sequence, even when evaluation accepts equivalent sets.

## How large is the decision problem?

[C] Counts below use C both seats and W/F seat 0. I independently counted possible answers with `contract.answers` and checked against `forced` and `skip`. There were zero discrepancies. This counts menu alternatives before whole-declaration validation.

| Distribution [C] | C | W | F |
|---|---:|---:|---:|
| Games | 240 | 240 | 24 |
| All asks, both seats | 158,030 | 152,822 | 12,149 |
| Reviewed seat asks | 158,030 | 82,671 | 6,223 |
| Exactly one answer | 54,488 | 54,258 | 4,579 |
| Single-answer share | 34.5% | 65.6% | 73.6% |
| Pass-only asks | 43,477 | 47,098 | 4,257 |
| Nontrivial asks | 103,542 | 28,413 | 1,644 |
| Asks/game, median / p95 / max | 587 / 1,208 / 1,803 | 302 / 628 / 2,293 | 249 / 351 / 366 |
| Nontrivial/game, median / p95 / max | 386 / 926 / 1,358 | 82 / 282 / 1,656 | 63 / 94 / 112 |
| Committed non-pass actions | 12,595 | 5,486 | 318 |
| Asks/commit, median / p95 / max | 1 / 3 / 11 | 2 / 6 / 12 | 2 / 6 / 8 |
| Nontrivial/commit, median / p95 / max | 1 / 1 / 4 | 2 / 5 / 10 | 2 / 5 / 7 |
| Multi-step calls, count / maximum length | 469 / 18 | 2,022 / 10 | 154 / 2 |

[C] Actions group by `act` from the chosen non-pass priority answer through its closing mark. Later resolution is separate. W's longest committed action starts at W142/561. C's starts at C191/758. C includes 77,025 passes among 89,636 nontrivial priority answers. A policy that always passes achieves 85.9% agreement on that task.

[I] Keep the sequential decomposition. The frequent short chains are tractable, and an early choice legitimately changes later options. Measure whole-action success alongside per-ask agreement. A student choosing a different mode can lose every downstream target label while executing a perfectly coherent alternative.

**The outcome clock deserves a separate experiment.** [R] `train.py:137–59,301–18,346–54` keeps observed pass-only positions for value and traces, while ordinary forced rows without observations disappear. `sources.py:260–90` applies λ on every retained transition. [C] At 0.97, twenty intervening steps multiply the trace coefficient by 0.544 even on policy. [I] Compare a trace advancing on decisions or action boundaries. Keep the raw frames. This is a Python-only choice.

## Decision-by-decision adequacy

[C] Counts are nontrivial menu choices before action filtering. [R] Task grouping follows `callbacks.yaml` and `contract/__init__.py:125–147`. The assessments are [I], supported by the implementation and examples above.

| Task | C | W | What is sufficient or missing |
|---|---:|---:|---|
| play_or_draw | 240 | 128 | Commanders and own list suffice. Teacher always takes play. |
| mulligan | 671 | 445 | Hand and deck available. First player should be explicit. |
| tuck | 191 | 205 | Correct count and cards. Preserve bottom order. |
| priority | 89,636 | 16,020 | Good variant identities and target union. Missing instantiated stack facts and continuing effects. |
| ability_one | 165 | 6 | Ability keys help. Distinguish stack occurrence and permissions. |
| ability_set | 136 | 2 | Membership works. Opening activations can be sequential. |
| mode | 204 | 152 | Mode text available through tables. Missing budgets and downstream feasibility. |
| announce | 40 | 765 | Ranges work. Distinguish quantity, cost occurrence and variable. |
| number | 44 | 14 | Legal numbers supplied. Purpose and related player can be lost. |
| target | 0 | 2,272 | Good candidate references. Preserve node and previous allocations. |
| divide | 0 | 10 | Subject and remaining range help. Preserve final assignment publicly. |
| cost | 0 | 185 | Part and step useful. Need occurrence, adjusted requirement and whole-set condition. |
| pay | 120 | 4,815 | Remaining mana on served path useful. Missing stock sources and restricted-pool distinctions. |
| color | 174 | 429 | Colour identities clear. Supply payment context at every relevant step. |
| unless_cost | 788 | 235 | None of C's 788 carries `need`. Distinguish mana, life, affected object and consequence. |
| confirm | 1,027 | 381 | Mode qualifier helps. Replacement, shown card and parameters can disappear. |
| trigger | 489 | 103 | Ability identifiable. Triggering occurrence can be ambiguous. |
| free_cast | 34 | 1 | Avoid duplicating a preceding acceptance. Preserve actual casting terms. |
| binary | 45 | 24 | Typed qualifier is good. Context of the alternatives matters. |
| entity_one | 596 | 30 | Visible candidates usually sufficient. Filter nested teacher calls. |
| entity_set | 691 | 237 | Good basic cardinality. Group, type and conditional stopping need support. |
| zone_one | 1,887 | 521 | Search candidates shown. Include destination and beneficiary. |
| zone_set | 0 | 47 | Reconstruct the joint search from the stock sequence. |
| zone_order | 578 | 167 | Specify destination and insertion convention. |
| scry | 471 | 164 | Correct look and partition structure. Remove pending-order shortcut. |
| pile | 1 | 2 | Face-up membership and face-down counts are appropriate. Very little evidence. |
| symbol_one | 116 | 26 | Typed symbols useful. Include affected card for keyword and counter choices. |
| name | 8 | 12 | Distinguish face selection from unrestricted naming. Blind labels and menu capacity required. |
| replacement | 59 | 85 | Ability options useful. Include the event being replaced. |
| trigger_order | 797 | 118 | Resolution-first convention is sound. Preserve occurrence causes. |
| attack | 2,672 | 457 | Whole validation sensible. Missing obligations and exert/enlist coverage. |
| attack_defender | 197 | 15 | Subject and defenders sufficient after repairing observation timing. |
| block | 1,401 | 330 | Sequential assignment appropriate after repairing timing and capacity. |
| damage | 64 | 10 | Attacker, recipient and constrained range useful. Remaining recipients should be explicit. |
| combat_order | 0 | 0 | Catalogue provision only. No evidence of learnability. |
| vote | 0 | 0 | Requires voting context and a model implementation. |

## Precon transfer and longer games

[C] The manifests contain 1,701 live and 6,586 precon card names. **5,993 precon names are outside the live pool.** Of 486 names exclusive to the 18 held-out precons, 462 are also outside live. The precon card embedding table covers every manifest name.

[C] Against the corresponding M14 ability tables, 137 of 2,250 distinct candidate keys in C's nontrivial asks were absent, accounting for 1,314 of 71,613 ability-option occurrences. F missed seven of 153 keys. [R] `encode.py:209–234` substitutes hashed symbols. [I] Track this by task and unseen card. A hash supplies identity without the semantic transfer intended by the text table.

**Naming already exceeds the default design envelope on precons.** [C] C239/851 encoded to 1,925 tokens with 1,756 names. The precon scripts contain at least 3,452 manifest names with a creature face. Psychic Paper in held-out `pc-103` asks for a creature name. [R] `V2Names:58–81`, `encode.py:63–70,502–521` and `train.py:137–158` imply that a full such menu exceeds 2,048 tokens and can discard an entire seat-game. [I] Change limits or score large menus separately in Python before collecting that corpus.

[C] W163 contains 35,120 events. Its largest retained history I measured was 199 events, producing 340 tokens at ask 2543. [I] Ordinary game length looks manageable in this sample. Persistent facts disappearing from the window and exceptional menus concern me more.

## Simplicity, the bar and earlier reviews

[I] Keep the raw diagnostic record separate from the training representation. A derived training store can omit engine labels, repeated ability text after table construction, unused event kinds and pass-only snapshots once the value-clock decision is settled. [C] `Zone` and `CardStatsChanged` alone account for 628,338 of C's 1,030,039 events. Neither enters model history. Preserve enough information to rebuild aliases and audit the reader.

[R] The most dangerous reading conventions are that option indices change in the seat view, stack positions count from the bottom while stack observations start at the top, trigger answers resolve first-item-first, a set can contain repetitions, and a payment `dead_end` can leave earlier expenditure standing. `act`, `call`, `par` and `ci` serve distinct purposes.

**What the bar missed.** [R] `v2-interface.md:299–314` principally tests disclosure, legal bounds, refusals, restoration, fixture coverage and unchanged play. [I] Add independent tests for the following properties.

- Changing a teacher's current or future answer cannot change its input.
- Changing a public decision-relevant fact changes the encoded input.
- Teacher and served menus match at corresponding points of an action.
- Every accepted prefix has a legal completion under all combined conditions.
- Equivalent answers, ordered subsets and automatic choices receive appropriate credit.
- Every served callback has genuine training examples, including held-out mechanics and large menus.
- The training clock and sampling distribution remain defensible across games of different lengths.

**Comparison.** [R] After writing my findings, I compared the relevant GPT, Neon and Opus reviews in `docs/ops/`. I still hold open GPT's original interface concerns about public announcements, mode budgets and ordered subsets (`gpt-v2-interface-review-2026-12-16.md:87–109`), Neon's teacher reconstruction and delegated callback findings (`neon-v5-built-review-2026-12-20.md:18`, `neon-v6-fixes-review-2026-12-21.md:134`), and Opus's concern about partial library knowledge (`opus-v2-interface-review-2026-12-16.md:188`). [I] The combat answer disclosure and the pending scry-order shortcut are additional reasons to hold collection.

[R] The earlier trigger-order inversion has been corrected in `V2Recorder:659–667` and `V2Controller:2643–51`. The latest results review's missing test cases received follow-up work. I would not reopen the pin on those grounds.

**What I found sound.** [C] Single-answer accounting matched throughout the reviewed seats. [R] The seat-specific option remapping, explicit stack-entry references, typed mana needs, repeated-mode representation, separation of attempted and applied answers, and distinction between undo and rollback are sound design choices. [I] Preserve them. The next proof should establish that a strong player could make the decision from the information supplied, and that the teacher was asked that same decision at that same point in play.
