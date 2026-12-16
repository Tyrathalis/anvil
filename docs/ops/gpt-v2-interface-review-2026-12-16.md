# Astra's review of the v2 interface freeze (2026-12-16)

Brief: `data/runs/gpt-2026-12-16-v2-interface/brief.md`. The commit reviewed is `90dbc20` ([v2-interface.md](../design/v2-interface.md) and `anvil/v2/contract/` as drafted that day, with the decklist setting). The review ran from 13:30 to 13:43 in a read-only sandbox. Neon was launched from the same brief and returned nothing: the account's weekly limit for Gemini models was spent until 12-19.

**Verdict as given:** do not split the sessions yet. Six things need settling first: occurrence identity, the information boundary, conditional legality, the decision and outcome records, delivery of the event stream, and hidden-card knowledge.

**The session's reading:** the verdict holds. Every finding the session checked held, and the first, on identity, means the draft could not have written a correct label for one priority ask in twenty. The freeze goes to a second draft before any session builds on it (`O-116`). The findings the session did not check are marked below and are not to be treated as established.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Two options of one ask share an entity and an ability key: 5.25% of priority asks, 17.47% of trigger-order asks, 0% of mode asks | Recomputed on 12 worker stores of `promo-e4-avg5arm-s0` (648 seat-games): 5,903 of 115,184 priority asks (5.12%), 183 of 913 trigger-order asks (20.0%), 0 of 389 mode asks | Holds on the sample. In 99 colliding priority pairs of one worker the two options agree in every stored field |
| Arm `s0`, `inv-0000`, game 17, ask 1234: two Amulet of Vigor triggers with entity 103 and key `f35b648a2c339195`, for Sandman and for Command Beacon | Read from the store | Holds as described. The order is a real choice and the draft's identity cannot tell the two apart |
| `AbilityKey.canon` puts the host's name in the key | `AbilityKey.java`, lines 89 to 94 | Holds. The Tamiyo example was not read |
| The deck is sorted before card ids are given out, so a visible card's id carries its rank in a hidden list | `Match.preparePlayerZone`, lines 214 to 225 | Holds. The comment says the sort is there to make ids a function of deck and seed |
| A retarget offers pairs of stack instance and target, and one object can occur twice | `ChangeTargetsEffect`, lines 78 to 92 | Holds |
| `answers` reports two answers for a set with repeats, two options and no picks allowed | Run in memory | Holds. Fixed with this filing |
| `open_picks` has no budget, so it allows mode picks that overspend | Run in memory | Holds. Not fixed: it needs the legality rule of the second draft |
| `check_ask` lets a literal onto any ask | Run in memory on a colour ask | Holds. Fixed with this filing |
| The schema and the frame check accept a decision with no observation, the heuristic answering the model's seat, a model answer with no log probabilities and a winner that is no seat | Each mutation run in memory | Holds, all four. The first three are fixed with this filing, each with a test. The winner is left: only `anvil.outcome` may read a game's end (ADR-0141, held by `tests/test_outcome.py`), so the check belongs to its adapter for version 4 in the second draft |
| The fixture does not show every answerer: it has no handover | The fixture's answerers listed | Holds. The note's claim is corrected |
| `chooseOptionalCosts` is still called by the engine | `PlaySpellAbility.java`, line 150; `ComputerUtilAbility.java`, line 411 | Holds. The row's `removed` is the contracts' intent for a cast from priority, and a cast from an effect has no priority ask to carry the combinations |
| `orderCosts` is called for costs of several parts | `CostPayment.java`, line 142 | Holds |
| `playTrigger` carries an optional trigger's acceptance | `TriggerHandler.java`, lines 533 to 551 | Holds for the lines read. The catalogue's note says the acceptance is hooked; where it is recorded is not written |
| Combat damage accepts a null answer, to assign another attacker first, and a null key for the defender | `Combat.java`, lines 921 to 938 | Holds |
| `isOrderedZone` sorts the hand and is not about the graveyard | `PlayerZone.java`, lines 88 to 91; `Game.java`, line 1325 | Holds. The row's note is corrected |
| A search can be limited to the top four cards or forbidden | `Player.getSearchableLibrary`, lines 3931 to 3940 | Holds. The note's sentence is corrected |
| `CombatChanged` can be the only notice of a change to combat | `SwitchBlockEffect.java`, line 182 | Holds for that effect |
| A roll of several dice fires an event a die and one for the roll | `RollDiceEffect.java`, lines 429 to 436 | Holds |
| The wire's close carries only the `end` record, so the records after a game's last ask never reach the server | `wire.proto`, `GameClose` | Holds |
| The stock answer to a land test was a nonland in all 44 cases; naming is asked 0.0365 times a seat-game | On the 12-worker sample: 20 naming asks in 648 seat-games (0.031); Lórien Revealed named for `Land` at `inv-0001`, game 27, ask 467 | The example holds and the rate is near. The count of 44 was not recomputed |
| The stock controller always chooses itself to start | `PlayerControllerAi.chooseStartingPlayer`, line 1102 | Holds. A fit record for that ask cannot beat a constant |
| The extraction pattern would miss a method that declares `throws` | `scripts/v2_engine_callbacks.py`, line 77 | Holds by reading. No method at the pin is lost: Astra reproduced the 136 |
| The classification of the 17 unread cost parts; the other 18 unenumerated rows as real choices; 26,456 of 26,524 library choices with the candidates hidden in today's observation; the cited lines for rearranging, shuffling and choosing modes; what `anvil.outcome.classify` needs; the blind teacher's table of names | Not checked | |

---

# Verdict — do not split the sessions yet

[I] The freeze has the right division of responsibilities, but six things need settling before independent implementation. They are occurrence identity, the information boundary, conditional legality, the decision and outcome records, delivery of the event stream, and hidden-card knowledge. Each affects all three builders. Discovering any of them after collecting the first rung’s games risks recollecting those games.

[R] I checked Anvil `90dbc20`, Forge `08a27b571b`, the specified jar, the agreed documents and the present implementation. [C] Regenerating the three lists from the jar in memory reproduced **136 callbacks, 40 cost parts and 60 event kinds**, exactly as checked in. That establishes the inventory. It does considerably less to establish its interpretation.

**Evidence key** — [R] read directly, [C] computed or derived, [I] inference or recommended change. Paths below are relative to `anvil/v2/contract/` unless otherwise indicated.

## 1. Identity will corrupt real training labels

[C] I streamed the 186 worker stores in both `promo-e4-avg5arm-s{0,1}-20261216-012818` arms, 5,000 games with the requested fork pin, schema 3 and pool `cf2ca6ba`. Among multi-option asks whose options all supplied `e,ak`, I counted asks repeating that pair.

| Callback | Repeated key / asks | Rate |
|---|---:|---:|
| Priority | 92,493 / 1,761,960 | 5.25% |
| Simultaneous trigger order | 2,237 / 12,803 | 17.47% |
| Mode | 0 / 6,861 | 0% |

[C] These are duplicate-key rates, an upper bound on semantically distinct collisions. In 1,396 trigger-order rows, returned ability descriptions also differed.

[C] A decisive counterexample is arm `s0`, `inv-0000`, game 17, ask 1234. Both Amulet of Vigor options have entity 103 and key `f35b648a2c339195`. Their triggers concern Sandman, Shifting Scoundrel (168) and Command Beacon (116). The subsequent untaps occur separately. Which resolves first is a real choice.

[R] `AbilityKey.canon` strips runtime trigger data but includes the host name. [C] Two Tamiyo, Seasoned Scholar effect instances in `s0/inv-0009`, games 247 and 253, incorporate `(80)` and `(83)` in that name and produce different keys for the same template.

[R] `Match.preparePlayerZone:218` sorts the deck before `CardFactory:172` allocates IDs. [I] A visible card's numerical ID can therefore encode its rank among hidden cards. Swapping unseen deck contents can change it.

**Replace** `store.schema.json`’s “a stack entry keyed by its host”, the ability identity definition, and `__init__.py:identity_key` with [I]

> Keep separate template and occurrence identities. Distinguish card incarnations, stack entries and their nodes, originating trigger and cause, cost variants and grants, target occurrences, cost-part occurrences and spendable mana classes. An option has a unique occurrence reference within its ask and typed semantic references. Replay resolves those references. The policy sees only observer-relative aliases and disclosed distinguishing features.

[R] `ChangeTargetsEffect:79–104` actually offers pairs of stack instance and target. The same creature can occur twice. A player or entity ID alone loses which occurrence is changed.

## 2. The information boundary is incomplete

**Replace** `docs/design/v2-interface.md`’s “Serving and training cannot disagree about the information set, because they share the function” and both Python view functions with [I]

> One projection of a frame prefix produces the complete policy input, including the ask, its context, options, masks, visible history and earlier picks. Every field has an explicit disclosure rule. Unknown fields fail closed. The critic has a separate projection.

| [R] Present route | [C/I] Failure and required correction |
|---|---|
| `view_obs` copies `glob`, players, stack and arbitrary extra card fields | Nested names, stack descriptions, targets and card-specific features survive. Allowlist typed fields, including public face-down characteristics. |
| Only hand/library IDs disappear | Face-down IDs remain linkable. Raw ordering of hand cards, private library rows and their count disclose relationships or another viewer’s knowledge. Aggregate unknowns by public zone counts and canonicalize after projection. |
| `sees` defaults other zones to visible | Sideboard and special zones need explicit rules. Hand controller, effective chooser and authorized viewer can differ. |
| No projection of `dec` | `lbl`, `f`, `abil.txt`, `host`, `subj`, candidate ordering, cardinality and bounds can all depend on hidden state. `TwoPilesEffect` can explicitly make piles face down. |
| `view_events` retains raw counters and defaults missing `see` to public | Private-event gaps, text and descriptions leak. `ChooseGenericEffect:111–143` emits a chosen mode before a secret collective disclosure. Use observer-local ordering and disclosure times. |

[C] The reverse failure is substantial. In 26,456 of 26,524 multi-option library-choice rows examined, all referenced library cards had `vis:none` in the present observation. Game 0, ask 65 in `s0/inv-0000` is a Prismatic Vista example. The searcher needs the authorized candidates’ identities.

[R] Also specify commander damage (`Player:724,2135`), mulligan counts, first player, announced values, existing targets and the seat’s own private choices. The current snapshot and proposed history do not guarantee them. `HIDDEN_ZONES` and `SHOWN_KINDS` also contradict the module’s claim to hold no game vocabulary.

## 3. Five forms do not establish legal answers

**Replace** `callbacks.yaml:forms`, the step definitions and `__init__.py:answers/open_picks` with [I]

> Each prefix supplies the legal next references and whether stopping, declining, cancelling or deferring is legal. The engine supplies conditional masks or issues another typed ask. Uniqueness counts complete legal answers. Store every mask needed to reproduce decoding. Finite number ranges and their subdivision are specified identically in serving and training.

[C] `open_picks` currently checks cardinality and repetition. It permits two three-pawprint modes on a five-pawprint Season of Loss. With repetition, two options and `min=max=0`, `answers` even reports two answers. `check_ask` permits arbitrary literals on every surface.

### Catalogue corrections

| Replace these rows | [R] Engine evidence and [I] replacement |
|---|---|
| `playTrigger: procedure`, `orderAndPlaySimultaneousSa: procedure` | `TriggerHandler:534–551`, `WrappedAbility:431` and the existing bridge expose optional acceptance, possibly by another decider. Record each actual acceptance exactly once. Specify resolution versus insertion order and preparation of simultaneous triggers. |
| `chooseOptionalCosts: removed`, cast procedures | `PlaySpellAbility:98,140–153` still calls it. Expand alternatives and optional combinations at every cast entry, including play effects. `playSaFromPlayEffect` returns success and can be mandatory. An earlier prompt may already have taken the choice. |
| `orderCosts: unenumerated` | `CostPayment:142` calls it for multipart adjusted costs. Enumerate cost occurrences and permissible ordering. `getCostDecisionMaker`, `applyManaToCost`, chosen and no-stack play procedures must route nested decisions. |
| `declareAttackers`, `declareBlockers` | Add band membership, declarer, global requirements, limits, menace, costs and assignment edges. `InputAttack:212–311`, `CombatUtil` and `PhaseHandler:640–850` show why independent sets fail. Detect assignments the engine silently removes. Undo the entire declaration. |
| `assignCombatDamage` | `Combat:920–937` accepts null to defer assigning this attacker and a null recipient key for the defender. Include assigning player, remaining attackers, prior damage, lethal requirements, ordering override, trample and zero allocations. Cover noncombat use too. |
| `chooseTargetsFor`, `chooseNewTargetsFor`, `chooseTarget` | Include targeting node, occurrence, dependencies, mandatory-target rules, filter, unchanged option and original divisions. `PlayerControllerHuman:2702–2755` allows an up-to total even for one target. Retargeting can redistribute existing amounts. |
| Scry, surveil, zone order, tuck | Name both piles and their destinations, specify top-first versus engine insertion order, and order affected piles independently. London tuck is an ordered subset. Opening-hand activations and splice also need ordering where applied in sequence. |
| `payManaCost: source`, `chooseManaFromPool`, convoke, mana combination | Distinguish activation, floating-unit spend, shard paid, conversion, restrictions, remaining cost, life and nested payments. Convoke is a card-to-shard map. `Different` restricts colour counts. `CostPayment:239`’s heuristic filtering cannot define legality. |
| Other sets and single picks | Model early termination for `chooseCardsToDiscardUnlessType`, exact count versus cancellation for costs, optional type, up-to vote, nullable announcement and mode budgets. Priority can return a list of grouped activations. Freeze its normalization and re-prompt semantics. |

[R] The other 18 `unenumerated` rows are real conditional choices too — starting hand, card state, blocker insertion, shield division, bidding, both assist decisions, stickers, crank and sprocket, and dice choices. [I] Give coverage rows real answer codecs. No traffic does not make their answers representable.

[R] Sideboarding and ante are genuine outside decisions. `cheatShuffle` runs in-game and should be explicitly constrained to identity. I found no additional independent choice in the `shown` rows. Full-control settings affect which decisions arise.

**Replace** `isOrderedZone`’s “the graveyard is not ordered in this ruleset.” [R] `PlayerZone:89` uses it for hand sorting. `Game.isGraveyardOrdered:1325` is separate.

### All 17 unread costs

[R] These classifications follow `HumanCostDecision.java` at the pin. [I] Replace `form: unread` with the following branches, including cancellation where applicable.

| Cost prefix omitted | Required answer |
|---|---|
| Behold, BeholdExile, ExiledMoveToGrave, GainControl | Eligible card set of specified size |
| Exert, Unattach | Source/singleton confirmation or specified-size set |
| Enlist | One eligible creature |
| PutCounter, Blight | Fixed source, conditional confirmation, or one eligible card |
| PutCounterYou | Confirm fixed amount |
| CollectEvidence | Graveyard subset meeting total mana value threshold |
| Forage | Branch between one Food and three graveyard cards |
| ExileFromStack | Specified number of stack spell occurrences, or forced all |
| GainLife, PromiseGift | Eligible player, with forced-all branch for GainLife |
| RemoveAnyCounter | Repeated card, counter type and quantity assignments |
| RevealChosen | No new selection |

[R] Also fix `CostChooseColor` to choose the requested number, and `CostRemoveCounter` to support counter allocations. `ask_row` currently accepts a cost step on **any** procedure and assigns only entity/symbol identities.

## 4. Freeze the record before the writer

[I] Replace the open objects and optional context in `store.schema.json` with the following required, versioned structures.

| Record | [R] Present loss or ambiguity | [I] Replacement |
|---|---|---|
| `game` | v3 `payrescue` disappears. `wid`, deck, commander, profile and checkpoint remain optional. Fork/search metadata is opaque. | Stable run/game/parent/branch IDs, deck and engine hashes, checkpoint, teacher, recipe, drill and sampling provenance, explicit legacy switches or retirement. |
| `dec` | v3 method/depth/arguments, error, targeting, mode and cast metadata lack a complete mapping. `obs` may be null. | Typed callback context, effective decider, action family, parent, attempt, position, cost/node/pile and mask. Require observations for decisions and skipped priority. Specify full critic state. |
| `ret` | v3 `v`, `oi`, raw answer tags, alternative/optional costs, modes, target subnodes and illegal-answer evidence lose replay information. | Attempted and applied structured answers, native conversion, refusal status, teacher identity, overrides and decision membership. Preserve nested entry/return order. |
| `mdl` | Pick log probabilities omit a defined stop convention, empty selections and coarse/fine numbers. | One probability per stochastic decoder transition, including stop. Define forced tails, temperature, greedy overrides, attempted picks and the decision-level ratio. Reserve search reference, rollout, allocation and checkpoint fields. |
| `mark`, `end` | No guaranteed inherited budget at a fork, complete action lifecycle, forward counts or independent failure ledger. | Branch cursor and inherited counters, exactly one terminal action mark, callback denominators, coverage, faults, retries, forward calls and knowledge-loss counters. |

[R] `anvil.outcome.classify` reads `status`, `winner`, `cap`, `draw_clock`. A v4 end alone cannot feed it. `Census:132` also keys the repetition guard on arguments and player, beyond callback and streak.

[I] Specify the authoritative `games.jsonl` join and adapter now. Preserve ADR-0141’s void precedence, caps over marked survivors, late-clock rule, copy stops and unique-winner scoring. Instrument the stack-depth guard at origin. A dead worker cannot write `end`, a failed record cannot reliably record its own failure, and a failed fallback may have no applied answer. Supply independent harness rows and an aborted-action representation. Engine refusal often supplies only a boolean.

## 5. The wire loses the tail

**Replace** `wire.proto`’s “A game closes with its `end` record” and the implicit delta protocol with [I]

> Every game has an independent monotone record cursor. Open, append, ask and close carry contiguous ranges. Close includes all outstanding records through end and is acknowledged. Duplicate ranges are idempotent. Gaps invalidate the game. Evaluation references an explicit branch, cursor, perspective and request ID.

[C] Currently the last `ret`, subsequent stock and forced decisions, undo, disclosures and events never reach the server. An entirely local game sends only its endpoints. `Eval.records` can resend an ask’s range. A copy needs inherited and subsequent in-memory history even when `events:false`.

[I] Define stream ordering, concurrent games, bounded chunks, deadline start/default/expiry, stale answers, drain, heartbeat and restart. On lost session state, void affected games or replay an acknowledged prefix. Pin all schema/catalogue hashes and checkpoint. Restore the present bridge’s explicit retry linkage, failure isolation and independently reconciled close counters. A single corrupt row must not shift subsequent answers.

## 6. Knowledge requires more than `rest`

| Replace this sentence in `docs/design/v2-interface.md` | Correction |
|---|---|
| “a search of a library, which shows the searcher every card in it.” | [R] `Player.getSearchableLibrary:3931`, `ChangeZoneEffect:1055–1119` include prohibited searches, top-four restrictions, `NoLooking`, delayed disclosure and changed deciders. [I] Learn exactly the disclosed range before asking. Set `whole` only after complete accounting. |
| “A card does not leave its owner's cards.” | [R] Tokens cease, copies and generated objects appear. [I] Track physical deck membership, multiplicity and incarnation separately from current face and controller. |
| “Every card the seat had placed in that hand goes” | [I] Remove certainty only for eligible possible departures. Keep known alternatives and zone constraints. A restricted hidden move can leave some cards certain. |
| “Its library is shuffled or reordered unseen.” | [I] Invalidate affected positions only. A private top-three rearrangement preserves a known bottom. An unseen removal below a known prefix preserves that prefix. A known top follows an actual draw, subject to replacement. |
| “Nothing here is a guess.” | [I] Two sightings of Island across shuffles do not prove two copies. Consulting physical IDs to resolve that ambiguity leaks information. Represent guaranteed multiplicities and constrained locations. |

[R] `RearrangeTopOfLibraryEffect:101` gives cards directly to the ordering callback. `Player.shuffle:1685` changes the zone before its event. Draws can batch disclosures, and direct `setCards` can reorder without a shuffle. [I] Instrument disclosure, permission, pre/post movement and reorder sites, including actual indices, before callbacks and triggers. Copy and restore this tracker with rollback while retaining legitimate disclosures.

[I] A basic tracker costs O(seats × cards) state and O(seats) per ordinary movement, more for affected ranges. Intern repeated deck multisets and benchmark deltas. `rest` alone permits impossible redeals. `AnvilRun.determinize:2766` also uses the actual unknown composition. Search needs constrained sampling without privileged knowledge.

## 7. Events need typed payloads and stricter retention

**Replace** `events.yaml`’s six `store:false` exemptions with [I] “Retain until same-point equivalence is demonstrated.”

[R] `GameOutcome` has outcome strings and match summary. `SnapshotRestored` has start/end boundaries. `PlayerPriority` records actual grants. `CombatUpdate` captures intermediate assignments. `CombatChanged` can be the only notification of changed combat edges (`SwitchBlockEffect:183`). `GameFinished` marks a distinct boundary.

[R] Missing payloads include retargeting (`SpellAbilityStackInstance.updateTarget:133`), ring bearer, maximum hand size, combat graph changes, mana quantities and retained/conversion changes, and actual reordered positions. `ZoneReordered` merely names a zone.

[R] `Chosen` overlaps `CardModeChosen`, `StackLeft` overlaps resolution/fizzle and removal, and controller changes can emit paired `Zone` records. [I] Define one authoritative delta and correlate overlapping notifications. Keep direct-event additions for genuinely silent paths.

[R] `CombatEnded` has flat lists, insufficient for combat history. `RollDiceEffect:431–436` emits individual and aggregate rolls. Random modes are excluded. [I] Retain declaration edges, deduplicate random outcomes, include visible random choices, and define the history window, zone filter and undo semantics separately from event storage.

## 8. Naming needs a legal baseline

[C] Seven naming cards confirmed against pool abilities and scripts. The sample yielded 365 asks in 10,000 seat-games, 0.0365 versus the audit’s 0.053. **All 44 Land answers were nonlands**, including Lórien Revealed in `s0/inv-0001`, game 27, ask 467.

[R] `PlayerControllerHuman:2915` applies the face predicate and then validates a correctly turned card instance. `ChooseCardNameEffect` trusts nonempty answers. Defined-card, explicit-list, random and exclusion branches differ. The 1,701 pool main names are insufficient to enumerate all faces.

[I] Replace “the faces of the game's pool that pass the engine's test” with the exact two-stage validation, explicit branch rules, canonical face enumeration and an empty-result rule. Restricting legal names to the pool needs an explicit exception to the no-missed-option contract.

[R] `PlayerControllerAi:1980–2082` uses opponent-controlled nonlands and deck keys on the generic path. Needle scores both sides’ cards. Consultation reads its own library for the special line only with the winning trigger available. Otherwise it falls through to generic naming. The list overload uses its supplied faces.

[I] The proposed teacher has no unique answer without a position. For an opposing Atraxa, Grand Unifier commander, no other known opposing card, and only Island revealed by Peacekeeper, its generic order gives:

| Card | Name and assessment [I] |
|---|---|
| Anointed Peacekeeper | Island. Wastes the tax. |
| Curse of Silence | Atraxa. Reasonable. |
| Disruptor Flute | Atraxa. Reasonable unless symmetrical costs matter. |
| Meddling Mage | Atraxa. Reasonable. |
| Petrified Hamlet | Abandoned Air Temple, first eligible land. Arbitrary. |
| Pithing Needle | Atraxa under generic ordering, ineffective. The adapted special scoring rule is unspecified. |
| Demonic Consultation | Atraxa without the winning line. Potentially decks its caster. |

[I] Consultation must account for placed library cards as well as `rest`. Resolve O-115 explicitly. ADR-0144 §33 still requires conditional handover. The first rung’s no-handover read needs reconciliation. [R] `chooseStartingPlayer` is another calibration problem — stock always chooses itself, so agreement cannot beat a perfect constant prior.

## 9. Tests and handoff

**Replace** “The tests then fail on any callback, cost part or event the merge added, dropped or changed” with [C]

> Tests compare checked-in names, callback parameters and event field names. They do not establish return types, modifiers, field types, jar provenance or behavioral coverage.

[R] The extraction regex also misses `throws` declarations. [I] Compare JVM descriptors and types directly, record jar hashes, and test dispatch and native-answer round trips.

[C] In memory, the schema and checker accepted a mutated fixture with null observation, stock answering a model seat, empty model log probabilities, winner 9 and zero totals. The alleged “every answerer” fixture omits handover. It reuses MAIN1 state before play, casts Change Equation on an empty stack before choosing modes and paying, later announces an unrelated X, uses Command Tower for naming and sacrifices a hand card. Sol Ring is outside the stated pool.

[I] Keep that fixture as a syntax example. Add executable golden traces for collisions, disclosure swaps including asks, declined and failed actions, nested payment, fork inheritance, partial delivery and outcome reconciliation.

| Builder | Decisions that must be shared before splitting [I] |
|---|---|
| Fork/controller | Occurrence allocation, masks, disclosure timing, rollback, callback normalization, branch cursors and terminal accounting. |
| Network | Observer aliases, typed context, order/stop semantics, prefix masks, history projection, numerical subdivision and sampling probabilities. |
| Reader/trainer | Position and decision grouping, attempted versus applied picks, replay joins, teacher provenance, fault weighting, inherited history and authoritative outcome adapter. |

**Release condition [I]** — publish a revised interface version with those definitions and golden traces. The encoder architecture, calibrated cap values, history length and allocation algorithm can remain open.

**Verification limitation [R]** — pytest could not create its temporary directory in the read-only sandbox. Automatic approval rejected the retry with “approval request failed.” I exercised the reference functions and malformed records in memory, but cannot report a completed pytest run. Neither checkout was modified.
