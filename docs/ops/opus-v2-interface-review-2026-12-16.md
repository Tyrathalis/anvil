# An Opus instance's review of the v2 interface freeze, second draft (2026-12-16)

The commit reviewed is `a339629` ([v2-interface.md](../design/v2-interface.md) and `anvil/v2/contract/` in their second draft, interface version 2). Astra was launched on it first and did not run: its usage limit was spent, as was Neon's (`data/runs/gpt-2026-12-16-v2-interface-draft2/`). The user had said that day that an Opus instance may come at a review from another direction. This one was a subagent of the session, run from 15:52 to 16:09, told to attack the reference functions and the stated rules with code and to write only in a scratch directory. It is not an outside reviewer: it is the same family of model as the session, and it was given a task and not the session's conclusions. Its programs are kept in `data/runs/opus-2026-12-16-v2-interface-draft2/`.

**Verdict as given:** no session should start yet. Three changes come first: a rule for the callbacks the engine fires while it lists options and tests costs, typed card references with `see` inside options and stack entries, and aliases that are not keyed on engine ids, with the global counters dropped.

**The session's reading:** the verdict held. Every finding the session checked reproduced. The three changes are made in the contract files the same day, with 14 tests, and each leaves the fork a named duty (the note's section "The second draft's review"). The findings the session did not check are marked below.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| `getOriginalAndAltCostAbilities` asks the controller for optional costs, and `CostAdjustment.adjust` asks it at lines 231, 266 and 359 | Read at the pin `08a27b571b` | Holds. `ComputerUtilAbility.java:411` and the three lines are as cited |
| On the model's seat almost all of this traffic is probes: 2,994 of 3,002, 2,188 of 2,279, 814 of 853, 3,473 of 3,661 in 150 games | Recounted on 135 games (five workers of `promo-e4-avg5arm-s0`) with a stricter rule: only the same seat's asks of these four callbacks may stand between | 4,323 of 5,596 (77%), 3,318 of 4,594 (72%), 1,904 of 2,287 (83%), 4,147 of 4,613 (90%). Holds in kind: most of the traffic is the listing's. The review's higher shares come from a looser rule the session did not rerun |
| One seat's convoke ask is answered inside the other seat's ask 444 times in 320 games | Not checked | Open |
| The catalogue gives convoke, delve and static choices `d: ask` | Read | Holds. `chooseOptionalCosts` was already `removed` in the catalogue; the note's sentence on its traffic was wrong and is corrected |
| A hidden card's name reaches a seat through an option's cause and a stack entry | Reproduced with the review's record | Holds. Fixed: `SeatView` hides by `see` everywhere, and `check_frame` refuses the unmarked reference |
| 38 order-ask options in the prototype frames name a card in the opponent's hand as a cause, and 28 name a card not in the observation | Not recounted | Open. The fix does not depend on the count |
| An alias links a face-down card to a card seen earlier; follows the writer's order; links a trigger's cause to a later play; moves with an opponent's undone action | The review's four attack pairs rerun before and after the changes | All four differed before. After: the undone action no longer moves the input. The first and third differ until the frame carries `sg` and `see`, which the attack frames do not. The second differs in the aliases of two cards that look alike, by the seeded draw, and carries nothing |
| Forge keeps a card's id across zones and gives a moved card a new timestamp at `GameAction.java:380` | Read | Holds |
| The ask's count across seats and the action id reach the policy | Reproduced | Holds. Fixed: neither is given |
| `cho`, an option's `f` and a cause's reference pass engine ids | Reproduced | Holds. Fixed: `cho` is aliased, and the other two are closed lists in the schema, which now refuses the review's records |
| 39 ability texts stand under several keys that differ only by an id, one under 19, in 200 games | Recounted on 135 games | 28 of 3,308 texts, one under 17 keys. Holds. It is a rule for the fork's key (the note's point 12), not built |
| `answers` agrees with a brute-force count on 30,000 asks | Not rerun | Taken as given |
| A budget leads the decoder to a dead end: weights 3, 1, 1 under 3 with two picks owed | Reproduced | Holds. Fixed, with an exhaustive test over three options |
| `_count_sets` takes 13.4 s at 24 options | Not checked | Open, and not fixed |
| `check_frame` accepts the listed broken frames, and raises `IndexError` on a seat of 5 | The review's mutation program rerun | 37 of 45 accepted before the changes and 30 after. The error is fixed. The rest are owed to the session that writes the store's checks |
| An ask with no options (13, 67 and 66 in 320 games) and a game stopped at an open ask are refused | Reproduced on built records; the counts not rechecked | Holds. Fixed: an empty forced set, and a stopped game may end on one open ask |
| A known place from the top does not shift when a card goes above it | Read in the note | Holds. The rule is added to the note; the tracker is not written |
| `sees` hides a face-down permanent from its controller | Reproduced | Holds. Fixed |
| A trigger's cause separates 101 of the 103 colliding trigger-order asks, not all | Recounted on the prototype frames with the trigger id left out | Holds: 101. The session's figure had counted the trigger id as part of the cause. Corrected in the note |
| All 7,223 identical priority pairs carry a cast permission and agree in every field | Not recounted; the session's own count of 12-16 was 6,625 identical asks | Consistent with it; the two count different things (pairs and asks) |

---

## Verdict

**No session should start yet. Three changes come first, and none is large.**

- **The fork controller.** It should not start until the draft says what the controller does with callbacks the engine fires while it lists options and tests whether costs can be paid (finding 1). The answer decides how the controller is built.
- **The store writer.** It can start once the schema types every card reference that sits inside an option, a stack entry or an open field, and carries `see` on it (findings 2 and 5).
- **The network session.** It should start only after `SeatView` stops keying aliases on engine ids and stops passing global counters (findings 3 and 4). Its whole input is `SeatView`'s output.
- **The store session.** It can start beside the fork once those land. The `check_frame` gaps (finding 7) only add checks.

The existing suite passes (32 tests) [C]. Every leak below passes `validate` and `check_frame`.

Scratch programs are in `/home/tyrathalis/.cache/claude-tmp/claude-1000/s/723150497594/scratchpad/opus-review/`: `seatview_attacks.py`, `fuzz_answers.py`, `mutate.py` and `frames.py`, which streams frames one game at a time.

## Findings, ordered by the cost of finding each one late

### 1. The engine calls the controller while it lists options and tests costs. The catalogue treats those calls as asks. [C][R]

**The enumeration asks the controller for optional costs.**
- `ComputerUtilAbility.getOriginalAndAltCostAbilities` calls `activator.getController().chooseOptionalCosts(...)` and keeps one variant [R].
- The prototype's priority enumeration (`AnvilOptions.buildPriorityOptions`) calls that function [R].

**Cost estimation asks the controller too.**
- `CostAdjustment.adjust` calls `chooseSingleStaticAbility` (line 231), `chooseCardsToDelve` (266) and `chooseCardsForConvokeOrImprovise` (359) [R].
- It does this during payability tests as well as during real payments.

**On the model's seat, almost all of this traffic is probes.** In 150 games of `promo-e4-avg5arm-s0`, these asks came straight before the same seat's own priority ask, with only other such asks between [C]:

| Callback | Followed directly by the seat's priority ask |
|---|---|
| `chooseOptionalCosts` | 2,994 of 3,002 |
| `chooseCardsForConvokeOrImprovise` | 2,188 of 2,279 |
| `chooseCardsToDelve` | 814 of 853 |
| `chooseSingleStaticAbility` | 3,473 of 3,661 |

**The other seat is called too.** In 320 games, one seat's convoke ask was answered while the other seat's ask was still open 444 times: 172 inside `chooseModeForAbility`, 158 inside `playChosenSpellAbility` and 114 inside `chooseSpellAbilityToPlay` [C]. With the model on both seats, the model would be asked inside its opponent's ask.

**Why it matters.**
- The catalogue gives convoke, delve and static choices `d: ask` (`callbacks.yaml`, lines 44, 51 and 94). If the controller sends them to the model, the stores fill with asks that never change the game.
- The kicked and unkicked variants offered at priority would depend on an earlier answer nobody records.
- The note pins the 23.8 `chooseOptionalCosts` asks a seat-game on "optional costs on a cast from an effect". In these frames they are the enumeration [C].

**Change.** Add a rule to the note and a catalogue column:
- A callback reached during option enumeration or a payability test is a probe. The fork answers it by a fixed engine-side rule, writes no `dec`, and counts it.
- The v2 enumeration lists every combination of optional, alternative and convoke/delve costs itself, as `occ.opt`/`alt`/`cost`, and never calls `getOriginalAndAltCostAbilities`.

### 2. A hidden card's name reaches the seat through options and stack entries. [C]

**The cause of the defect.** `SeatView._ref` drops the key `see` but does not hide what it marks. `_strip` is applied only to events.

**Repro** (against `K.SeatView(header, 0)`):
```python
opts=[{"id":{"e":13,"ak":"71137e6fc3d17b5a"},
       "occ":{"cause":[{"k":"Card","r":{"e":44,"n":"Counterspell","see":[1]}}]}}, ...]
view.ask(dec)["opts"]  ->  ...{"r": {"e": 1, "n": "Counterspell"}}
```
The same happens in `obs.stack[*].occ`. The record validates.

**It happens in real frames.**
- In the 240 prototype games, an Orcish Bowmasters or "opponent draws" trigger's cause is `Card=c<id>` for a card in the asking seat's opponent's hand: 38 order-ask options [C].
- Another 28 causes name cards that are not in the observation at all.

**Change.**
- `SeatView` hides by `see` wherever an entity reference appears: ask, options, `occ`, stack, `tgt`, `subj`, players.
- The schema requires `see` on every card reference inside `occ.cause` and `tgt`.
- `check_frame` refuses a reference to a card hidden from the asking seat that carries no `see`.

### 3. The alias rule carries engine identity and order. [C]

`seatview_attacks.py` holds each repro as two frames that a player could not tell apart. Each pair gives seat 0 different input:

1. **A face-down card is linked to a card seen earlier.** An opponent's hand card is revealed and gets alias A. Later a card from that hand is cast face down. In world A the morph keeps `e` and comes back as alias A; in world B it gets a new alias. Forge keeps a card's id across zones: 392 library→hand and 61 hand→library moves under one id in 40 games [C].
2. **Aliases follow the writer's listing order, and ids are ranks in the name-sorted deck.** In the frames, ids are a card's place in its owner's alphabetically sorted deck (Cemetery Prowler 12 … Swamp 72) [C]. Two cards are manifested face down together, then one is turned up as "Zeta". Its alias says whether the other card sorts before or after "Zeta".
3. **A trigger's cause links a drawn card to its later play.** The cause of a Bowmasters trigger gets an alias, and the card shows that alias again when it is cast.
4. **An undone action of the opponent still moves the seat's aliases.** Its events are aliased before the undo mark removes them.

**Why it matters.**
- This contradicts the note's own rule for `rest` ("never by the engine's ids").
- It contradicts `view_obs`'s docstring ("nothing links it to a card seen before or after").
- The suite's swap test maps ids by `5000-v` but never changes listing order, so it cannot catch this.

**Change.**
- Key an alias on the object, not the card. Forge gives a moved card a fresh game timestamp in `GameAction.changeZone` (line 380) [R], so (id, timestamp) would serve.
- Issue a new alias when a card passes through a place the seat cannot follow. That is the tracker's "placed" state, so reuse it.
- Give aliases to cards first seen together in an order independent of the frame: by view content, with ties broken by a per-game seeded draw.
- Extend the swap test to permute listing order and to assign ids as ranks in a name-sorted deck.

### 4. Global counters reach the policy. [C]

- `ASK_KEPT` passes `s`, the ask count across all seats. Two frames that differ only in how many asks the opponent got (one versus two; a refused attempt) give seat 0 different input.
- `act` is also passed. If action ids are counted across seats, as the fixture suggests, its gaps reveal the opponent's undone actions.

**Change.** Drop `s` from the view. Replace `act` with an ordinal counted within the seat.

### 5. Open fields carry engine ids, and `ak` itself changes with them. [C]

**Fields with no closed shape.** `cho` is copied without aliasing (`{"e":55}` reaches the seat raw). So are `f`, any key but `e` inside `occ.cause.r`, and `q`. The `f` case `{"tg":[55]}` is the prototype's target union.

**Causes hold more than cards.** In the prototype frames the cause roles include `SpellAbility` (465), `CurrentCastSpells` (465), `SpellAbilityTargets` (99), `SourceSA` (33) and `Map` (3) [C]. The schema leaves `r: {}`, so the fork may write an ability id that no reader aliases.

**`ak` hashes text that contains card ids.** In 200 model-seat games, 39 canonical ability texts appeared under several keys that differ only by an id [C]. Examples: `Sacrifice Warrior Token (208)…`, `Exile Ragavan (#) at end of combat`, `D:Glacial Chasm (#): Cumulative upkeep…`. One text had 19 keys. So the note's "an engine id never leaves the class" is false.

**Change.**
- Type every open field in the schema, and have `_closed` refuse what it cannot type.
- Specify the cause's reference forms: card with `see`, player, ability as (host, key), number.
- Strip `(digits)` from every position of the canonical text, not just the trailing " by X (id)".

### 6. Legal answers. [C]

**Count of answers: no fault found.** `answers` agreed with a brute-force count on 30,000 random asks covering every form, with and without repeats and a budget, and with degenerate bounds.

**`open_picks` and `check_answer` agree.** Every sequence one allows the other accepts, and the reverse, except as follows.

- **A budget lets the decoder reach a dead end on an ask that has a legal answer.**
  ```python
  d={'form':'set','opts':[{'id':{'num':i}} for i in range(3)],'min':2,'max':3,
     'cond':{'budget':{'total':3,'w':[3,1,1]}}}
  K.answers(d)==1; K.open_picks(d,[0])==([], False)   # pick 0 is open; nothing can follow
  ```
  Change: `open_picks` keeps a pick only if the smallest weights still open can complete `min`.
- **`_count_sets` grows exponentially** when the minimum cannot be met under the budget: 13.4 s at 24 options (min 12, total 11).
- **`decoder_steps` is consistent with its own definition** (forced picks count, a forced stop does not).
- **`check_answer` accepts any order of a set's picks.** A teacher's label therefore needs a fixed order for imitation, and none is stated [I].

### 7. `check_frame` and the schema

**Mutations that were accepted** [C] (`mutate.py`):
- Two `end` records; `end.n.asks` of 999; a winner not among those marked; cause `win` with nothing marked.
- A turn that goes backwards.
- An undo mark carrying the other seat's `p`; a commit after an undo of the same action; an ask of an undone action answered after its undo; `ai` going backwards; `att` not increased on a retry.
- An event whose `act` or `s` names nothing.
- An event that names a hidden card with no `see`.
- Five log probabilities on a model's number ask; a positive log probability; a fault with no `try`; a model answer that carries `try`.
- `vis` naming a seat that does not exist.
- Two library cards at `top` 0; `top` on a card that is not in a library.
- A placed card also listed in `rest`; `rest` for an owner that is not a seat; an unearned `whole`.
- A hand count that disagrees with the hand's cards; two cards with one `e`.
- An option or `host` that is not in the observation.
- An option on a card hidden from the asking seat.
- A handover or a fault on the heuristic's seat; an undo mark with no `why`; `whole` on a yes-or-no ask; `ap` of 5.
- Raw ids in `f`, `cho` or a cause.

**A mutation that crashed the checker.** A `dec` with `p` of 5 makes `check_frame` raise `IndexError` instead of reporting.

**Legitimate frames that are refused** [C]:
- **An ask with no options.** The engine makes these: `choosePermanentsToSacrifice` with min 1 and nothing valid, `chooseSingleEntityForEffect` and `chooseSingleCardForZoneChange`. There are 13, 67 and 66 in 320 games. Written as v4, forced or not, they fail with "no legal answer". The draft should state their form: for instance, forced with the empty answer and the bound clamped to the options there are.
- **A game that stops at an unanswered leaf ask** (`cause: stop, reason: leaf`) fails with "ask 16 has no answer" [C, constructed]. I infer that a search copy writes frames like this [I].

### 8. Hidden cards

- **A place from the top must shift when cards go above it** [I]. Say seat 1 knows seat 0's top card X. Memory Lapse puts the countered spell on top, seen by name. X is now second. The note gives no rule that shifts `top`. A tracker that leaves X at `top: 0` then reads seat 0's next draw as "X drawn into the hand", which is false. Change: a place is recomputed for every card that enters or leaves above it, and it is lost when that count is unknown.
- **"Most copies identified at one time" is ambiguous** [I]. It may count cards visible at once or cards placed at once. The second is what is sound.
- **A seat does not see its own face-down card by the zone default** [C]. `sees` hides a face-down card from its controller unless the fork writes `vis`. The default should include the controller.
- **The format forgets some knowledge a player holds as certain** [I]. Examples: "X is one of the top two" after an opponent's scry, or "these three are the bottom three" after Gonti. The note accepts this loss, but these are certainties, not guesses.

### 9. Misstated

- **"A trigger's cause separates all 103 trigger-order asks."** It separates 101 [C]. In two asks a pair shares cause and key and differs only by trigger id: "When it dies or is exiled, return it…", twice on one card. Such a pair gets an ordinal, which is fine.
- **"An engine id never leaves the class."** See findings 3 and 5.
- **The attribution of `chooseOptionalCosts` traffic.** See finding 1.

## What did not break

- `answers` against brute force.
- `open_picks` and `check_answer` against each other, outside budget dead ends.
- `decoder_steps` against its definition.
- **The identical priority options.** All 7,223 identical pairs carry a cast permission (`mp`) and agree in every prototype field, so merging them is safe. The pairs that differ (26 asks) differ by the permission's host, which `occ.perm` keeps [C]. This is consistent with the stated cause; I did not trace the engine's double listing to a line.
- **Other asks that carry options in the frames** (targets, modes, entity and zone choices, scry, discard, sacrifice) showed no identity collisions [C].
- Schema refuses unknown fields, and the fixture's swap test passes.

## What I did not get to

- **Collisions on replacement and static options.** v3 frames record no options for them, and `AbilityKey` has no key yet for a static or replacement ability ("not yet an option kind on the wire" [R]).
- The wire cursor and close, and the `held` count's semantics.
- `events.yaml` store marks; the catalogue rows beyond those above; the 17 unread cost parts.
- Games with more than two seats.
- Whether a face-down spell's `ak` on the stack names the card.
