# An Opus instance's review of v2's payability check, in six rounds (2026-12-18)

Reviewed: the fork's `forge.ai.anvil.V2Check`, the listing's mana test and target test (`O-072`), from `c16677017a` to `de84a1bdb7` on the branch `v2-build1`. The payability session started it 12-18 as a subagent beside the check's first proof runs, briefed to break the claim that the check never closes an option that could be played, and sent it back five times, each time at the commit that closed its last findings. It built and ran tests in a worktree of its own (`../forge-chk-review`), played no game through the harness, and committed and pushed nothing. The six rounds took about 33 minutes of its own time in all. Its files are under `data/runs/opus-2026-12-18-check/`: `review.md` to `review6.md`, a test class for each round and the logs. The rounds below are as they were given, with their headings set two levels down.

**Verdict as given:** the claim was broken in each of the first five rounds, and not in the sixth. Twelve boards were built on which the listing closed an option and the stock cast path then cast it. They have one cause. The cast changes the card, chooses and pays before the engine reads the cost and asks the targets, and the listing reads before the cast. Round 1: the cast zone and the cast ability are set, and what a static gives a spell only on the stack. Round 2: the card is put in the face being cast. Round 3: targets are chosen before the cost is read. Round 4: the move to the stack is itself an event a condition waits for, and parts of a cost that are not mana may be paid first. Round 5: an ability's own reduction. Rounds 4 to 6 each gave a table of every step of the cast against what the check does with it: the cost, the mana and the targets.

**The session's reading:** every demonstrated board holds. Eleven of the twelve are now cases of `V2CheckTest`, and the twelfth (Stomp beside High Seas) is closed by the same guard as its neighbour. The corpus read of 240 games found none of the twelve in its audit arm and one of them in its recorded arm (Not of This World, round 3's class), so the read alone would have passed a check that was unsound; hand-built boards by a reader briefed to break it found what play did not. After round 4 the rule for cost statics was turned round: it had named hazards one at a time and been broken four times, and it now names what is safe and leaves the rest unread. That rule held in rounds 5 and 6. What the tables leave with no guard is in the registry (`O-168`), and none has a card.

## The session's checks

| Round, finding | Check | Result |
|---|---|---|
| 1. A reduction for spells cast from a graveyard is not applied (Gravebreaker Lamia), and mana only such a spell may spend is not counted (Altar of the Lost) | `CardProperty` tests `wasCastFrom…` against the card's cast zone and cast ability, and `pay0` set the zone alone, for the adjustment alone | Holds. Fixed in `295ee46cb5`: both are held on the card through the whole read and put back. A whole-state walk of 5,585 listings reads the same 35 field names with the tests on and off |
| 1. Convoke given only on the stack is not seen (Chief Engineer), and a commander whose own static works only on the stack (Liesa, Shroud of Dusk) | 99 scripts hold a continuous static with `AffectedZone$ Stack` that adds a keyword | Holds. Fixed in `295ee46cb5`: every spell stays open while such a static is in play (`stack:grant`), and a spell whose own cost static works only on the stack stays open (`stack:coststatic`) |
| 2. A split half and an adventure are read with the whole card's types and colours (Stomp beside Goblin Electromancer and High Seas, Wear beside Gloom, Ice at Paladin en-Vec) | `Card.setSplitStateToPlayAbility` runs before the cost is read and the targets are asked | Holds. Fixed in `46b42f2fb2`: a spell whose cast changes the card's face is read by neither test (`face`, `tgt_open:face`). The switch is not made inside a listing, since it animates a bestowed card and takes a timestamp for a prototype |
| 3. A reduction counted from the spell's targets is read as nothing (Battlefield Thaumaturge, Hinata, Dawn-Crowned) | Rule 601.2c before 601.2f; the scripts' 180 counted reductions were surveyed | Holds. Fixed in `d92338f418`, and by the rule of round 4. The recorded arm of the first corpus read found the same class on its own: the heuristic cast Not of This World, which the test had closed |
| 4. A reduction with a number for its amount and a condition the cast meets (Wilt in the Heat, cast from the graveyard) | The check looked only at amounts. The round's table has nine rows with neither a reproduction nor a guard | Holds. Fixed in `15b16dd57b` by turning the rule round: a cost static is read only when every parameter, its amount and every word of its filters is of a kind a cast does not change. A failed mana restriction is believed only when it is plain, and a spell the seat does not own or whose text was changed is read by neither test |
| 5. An ability's own `ReduceCost` counted from its target (Raft Security Officer) | `CostAdjustment` reads the parameter beside the statics | Holds. Fixed in `de84a1bdb7`: read only when its amount is a number (`coststatic:param`). The round's mana table found no mana the stock payer has that the test does not count; its row 14, a source's own cost read too high, is fixed in the same commit |
| 6. No break. Three rows of the target table have no guard and no card | Not run again | Taken as given. Two are closed in `525a86a59f`: the target test holds the cast zone and cast ability as the mana test does, and takes no count for an ability that announces a type. The third, a target legal only once the spell is on the stack, is in `O-168` |
| The tables' rows left open | By reading | In `O-168`: a mana ability the play test refuses at the listing and allows once other parts are paid (Lys Alana Dignitary beside Natural Order; the stock payer refuses the cast, and the person's payer is not run), a combination of more than four optional costs the listing does not build, and a target legal only on the stack. A reduction with a floor (`MinMana`), the one kind whose result turns on the order two reductions are applied in, is unread |


## The first round as given

### Review of V2Check soundness (fork commit `c16677017a`), 2026-12-18

#### Verdict

The soundness claim does not hold: four boards were built where `V2Check.pay` closes an option with `pay:count` and the stock AI then casts the same option through the engine's cast path, paying it in full. All four share one cause. The check reads the cost and the mana with the card where it is (hand, graveyard, command zone), while the engine reads both with the card on the stack, its cast zone set and its cast ability recorded. So anything that applies only to a spell on the stack, or only to a spell "cast from" a zone, is missing from the bound. `V2Opt.most` has the same gap: on a board with a granted convoke it returns 0 where the seat can pay two kicks.

#### Demonstrated

The test class is `V2CheckReviewTest.java` in this directory, and in the worktree at `forge-gui-desktop/src/test/java/forge/ai/anvil/`. Each case first plays the option the listing built (`b.sa`) through `ComputerUtil.handlePlayingSpellAbility(p, sa, null)`. It asserts that the card reached the stack and that the expected sources were tapped. Only then does it assert that `b.shut` is null. So every failure below is on the last assertion, after the cast had succeeded.

Command, run from `/home/tyrathalis/Everything/Projects/forge-chk-review`:

```
DISPLAY=... XAUTHORITY=... ~/.local/opt/maven/bin/mvn -o -P windows-linux -pl forge-gui-desktop -am test -Dtest='V2CheckReviewTest' -Dsurefire.failIfNoSpecifiedTests=false -DfailIfNoTests=false
```

Result: `Tests run: 5, Failures: 5, Errors: 0`. The full log is `run2.log` in this directory.

1. **A cost reduction for spells "cast from your graveyard" is not applied (Gravebreaker Lamia).**
   - Board: Gravebreaker Lamia, one Swamp, and Lingering Souls in the graveyard.
   - The rules: Lamia's static is `ValidCard$ Card.wasCastFromYourGraveyard ... Amount$ 1`, so the flashback cost {1}{B} becomes {B}.
   - Listing output: `shut=pay:count need=2 have=1 reach=1`.
   - Engine: `cast Lingering Souls -> true stack=1 zone=Stack`, and the Swamp is tapped.
   - Cause: `V2Check.java:545-549` sets `castFrom` but not `castSA`. The property `wasCastFrom...` (`CardProperty.java:1926-1945`) is false when `getCastSA()` is null, so `CostAdjustment.adjust` skips the static.
   - Reach: 14 scripts carry `Mode$ ReduceCost` with a `wasCast...` `ValidCard` (grep of `cardsfolder`). Among them are Lamia, Patrician Geist, Emet-Selch, Commander Liara Portyr, Fortune Teller's Talent, Savvy Trader, Sage of the Beyond, Shellfish Scholar and Bilbo.
2. **A mana restriction tied to where the spell is cast from fails (Altar of the Lost).**
   - Board: an untapped Altar of the Lost alone, and Lingering Souls in the graveyard.
   - The rules: the Altar makes `Combo Any`, two mana, with `RestrictValid$ Spell.wasCastFromGraveyard+withFlashback`, so it pays the flashback {1}{B}.
   - Listing output: `shut=pay:count need=2 have=0 reach=0`.
   - Engine: the cast succeeds and the Altar is tapped.
   - Cause: `meetsManaRestrictions(sa)` is called at `V2Check.java:609` and `:630`. By then the `finally` at `:586-590` has already put `castFrom` back to null, and `castSA` was never set. The test reaches `sa.isValid` at `AbilityManaPart.java:455` and fails.
   - Reach: 5 scripts carry `RestrictValid` on `wasCast...`: Altar of the Lost, Interdimensional Web Watch, Lord of the Forsaken, Mmmenon, and Rootcoil Creeper.
3. **Convoke or improvise granted to spells on the stack is not seen (Chief Engineer).**
   - Board: Chief Engineer, three Grizzly Bears, no land, and Juggernaut in hand.
   - The rules: Chief Engineer has `Affected$ Card.Artifact+YouCtrl+wasCast | AffectedZone$ Stack | AddKeyword$ Convoke`, so four creatures pay Juggernaut's {4}.
   - Listing output: `shut=pay:count need=4 have=0 reach=0`.
   - Engine: the cast succeeds, and all three Bears are tapped for convoke.
   - Cause: `unread` at `V2Check.java:761-762` tests `host.hasKeyword(CONVOKE)` with the card in hand, where a static limited to the stack does not apply. The `board` scan at `:201-222` looks for no static that grants convoke, improvise, delve or assist.
   - Reach: 25 scripts grant one of convoke, improvise, delve, affinity or assist with `AffectedZone$ Stack`. Among them are Chief Engineer, Inspiring Statuary, Ironheart, Fallaji Wayfarer, Current Curriculum, Archway of Innovation and Hoarding Broodlord. The grep is loose and may over-count a few.
4. **A commander's own cost static that works only on the stack is not read, while the commander tax is (Liesa, Shroud of Dusk).**
   - Board: three Plains, two Swamps, Liesa in the command zone as commander, cast once before.
   - The rules: Liesa's `ReduceCost ... Amount$ X | EffectZone$ Stack` takes off the {2} tax, and a `RaiseCost ... PayLife<X>` replaces it with 2 life. Her cost is 5 mana and 2 life.
   - Listing output: `shut=pay:count need=7 have=5 reach=5`.
   - Engine: the cast succeeds, all five lands are tapped, and life went from 20 to 18.
   - Cause: `CostAdjustment.adjust(Cost...)` at `:57-62` adds the tax from `castFrom`, which the check sets. The reduction is on the host with `EffectZone$ Stack`, and it also needs `wasCastFromCommand`, so it does not apply from the command zone.
   - This card matters for the precon target, because it is a commander.
5. **`most` is below what can be paid (smaller claim).**
   - Board: Chief Engineer, three Bears, no land, and Everflowing Chalice in hand.
   - `V2Opt.most(game, p, sa, Cost "2")` returns `0`, where four creatures could convoke {4}, which is two multikicks.
   - The number is run. That the AI would pay the kicked cast is argued, not run: it is the same convoke path as case 3, applied to generic mana.

**A fix, suggested and not tested.** The four cases go away if `pay0` reads the cost and the restrictions the way the cast does: with `castSA` set as well as `castFrom`, and with both held across the restriction tests, not only across `adjust`. A spell's statics with `AffectedZone$ Stack` or `EffectZone$ Stack` also have to be applied. Short of moving the card, the sound cheap guard is to leave a spell open whenever the board or the host holds:
- a static with `AffectedZone$ Stack` that adds a keyword;
- a cost static with `EffectZone$ Stack`;
- a cost static or a mana restriction whose text contains `wasCast`.

#### Argued (not run)

- **Other cast-dependent properties have the same gap.** A ReduceCost or a mana restriction on `wasCast` alone, on `Spell.Kicked`, or on `isCastFaceDown` is read without a cast SA. Kicked variants are built by `addOptionalCosts`, so `Spell.Kicked` probably holds, but I did not check it.
- **Liesa is not alone.** Any card whose own statics carry `EffectZone$ Stack` is read wrong from hand. The grep finds only Liesa among ReduceCost statics. RaiseCost statics read from the stack only make an option wrongly open, which is safe.
- **The target test probably shares the zone gap, though I found no card.** A target legality that reads the host as a spell on the stack (its `castFrom`, or a keyword granted on the stack) would be counted from hand. I found no concrete card in the time.
- **Neutrality looks sound but was not proved.** `CostAdjustment.adjust(Cost, sa, false)` always calls `sa.setMaxWaterbend(result)`. For a card with no waterbend the field stays null, so nothing changes. For a waterbend card the field is written, but `unread` returns before `adjust` runs, so the write happens only on a later listing, and that write is the same as the real cast's. The test-mode `adjust(ManaCostBeingPaid…)` would write `clearTappedForConvoke`/`addTappedForConvoke` and call `clearDelved`. Those paths are reached only for convoke and delve hosts, which `unread` already sends out early. Case 3 shows a hole in that early exit, but the exit is on `host.hasKeyword`, the same test `adjust` uses, so the write is still not reached. `getAllCandidates` calls `applyTargetTextChanges(sa)`, which is the engine's own idempotent write.

#### Tried to break, could not

- **Hybrid and colourless shards.** `ManaCostShard.canBePaidWithManaOfColor` returns true for any colour on {2/B}, false for coloured mana on {C}, and true for anything on generic. Snow is over-permissive. None of these can close wrongly.
- **Phyrexian shards** are dropped from the need, so they only make options wrongly open.
- **The Signet fixpoint.** Two Signets and one land give reach 3, and no source is dropped.
- **Targets on subs.** `SpellAbility.setupTargets` asks for targets on every node that uses targeting, with no condition skip, so counting every node's `getMinTargets` matches what the engine asks.

#### Not done

- I did not search mana abilities whose `canPlay()` changes inside a payment, or sources outside the zones `V2Opt.sources` walks.
- I did not check split, adventure and MDFC faces, or `SetCost`.
- I did not look at charm restrictions in depth.
- I did not probe the `types()` parsing against every `Produced` form.
- I wrote no neutrality test that hashes the game state before and after a listing.

## The second round as given

### Review of V2Check, second round (fork commit `295ee46cb5`), 2026-12-18

#### Verdict

The fix closes the four boards of the first round, but the same cause is still open by another road: a card's face. Neither the mana test nor the target test puts the card in the face being cast. So an adventure, or a half of a split card, is read with the characteristics of the whole card in hand, while the engine reads it on the stack with the characteristics of that face alone. I demonstrated four boards where the listing closes an option and the stock AI then casts it: three by cost (`pay:count`) and one by targets (`tgt:targets`). I found nothing in round one's other roads (granted keywords, `EffectZone$ Stack` statics, `CastSa`, the `Produced$` forms) that the fix leaves open.

#### Demonstrated

The test class is `V2CheckReview2Test.java` in this directory, and in the worktree at `forge-gui-desktop/src/test/java/forge/ai/anvil/`. Each case does the same four steps:
- It finds the face's option by `b.sa.getCardState().getName()`.
- It plays that option through `ComputerUtil.handlePlayingSpellAbility(p, sa, chooseTargets)`, where the consumer sets the target on the node that targets.
- It asserts the spell is on the stack and its lands are tapped, or for the target case, that the target is held.
- Last, it asserts `b.shut` is null.

Command: the brief's mvn line with `-Dtest='V2CheckReview2Test'`, at `295ee46cb5`. Result: `Tests run: 4, Failures: 4`, each on the last assertion. Log: `r2c.log`.

**The cause is the same for all four.** The AI's cast path calls `source.setSplitStateToPlayAbility(sa)` before it moves the card and pays (`ComputerUtil.java:114`). `V2Check.pay0` and `pay1` never set the card's state; a grep of `V2Check.java` for `setSplitStateToPlayAbility`, `setState` and `getCardState` finds nothing. Nor does `V2Check.targets`. So `CostAdjustment` tests each cost static's `ValidCard` against the card in its `Original` state: an adventurer is the creature, and a split card is both halves together. `getNumCandidates` tests protection against the same state. The rules read the face alone (715.3b, 709.3b), and so does the engine.

1. **An adventure misses a reduction for its own type.**
   - Board: Goblin Electromancer ("Instant and sorcery spells you cast cost {1} less"), one Mountain, Bonecrusher Giant in hand.
   - Stomp is an instant at {1}{R}, so it costs {R}.
   - Listing: `shut=pay:count need=2 have=1 reach=1`.
   - Engine: `cast Stomp ... -> true stack=1 zone=Stack`, and the Mountain is tapped.
2. **An adventure reads a raise that fits only the creature.**
   - Board: High Seas ("Red creature spells and green creature spells cost {1} more"), two Mountains, Bonecrusher Giant in hand.
   - Listing: `shut=pay:count need=3 have=2`.
   - Engine: Stomp is cast for {1}{R}, and both Mountains are tapped.
3. **A split half reads a raise for the other half's colour.**
   - Board: Gloom ("White spells cost {3} more"), two Mountains, Wear // Tear in hand, an Ornithopter for the opponent.
   - Listing: `shut=pay:count need=5 have=2`, because the combined card is white.
   - Engine: Wear (red, {1}{R}) is cast at the Ornithopter, and both Mountains are tapped.
4. **The target test has the same cause.**
   - Board: Fire // Ice in hand, two blue mana floating, and no permanent but the opponent's Paladin en-Vec, which has protection from red.
   - Listing: `shut=tgt:targets`, because the source counts as red while the combined card is in hand.
   - Engine: Ice (blue) is cast with the Paladin as its target, and the stack's ability holds the target.
   - By the rules this is legal: targets are chosen after the spell is on the stack (601.2c), where only Ice's characteristics exist (709.3b).
   - The AI path with a target consumer checks only `isTargetNumberValid`, so the engine evidence here is that the stack accepted the target. The legality itself rests on the rules.

**Reach.** The cause covers every adventure, every split card and every modal double-faced card's back face, against any cost static or protection that reads colour, type or mana value. Commander precons carry many adventures and MDFCs.

**A suggested fix (not tested):**
- In `pay0`, when `sa.getCardStateName()` is not the card's current state, call `host.setSplitStateToPlayAbility(sa)` for the read and restore the state in the `finally`. The engine's play test does this itself in places; look at how `getAllPossibleAbilities` handles state.
- Do the same around the target count, or leave such options open, for example as `stack:face`.

#### Argued (not run)

- **Modal double-faced back faces** have the same cause, since the card in hand is its front face. I did not build a board for one.
- **Holding `castSA` is not made cheaper by any script I found.** A grep finds no `ReduceCost` whose `ValidCard` or `ValidSpell` reads `CastSa`; the `CastSa` statics found are all `RaiseCost` (Spell.MayPlaySource). The held `castSA` is the option's own ability, which is the ability the real cast records. A `ThisTurnCast` count does not include the spell during its own payment in Forge, in the listing or in the real cast. I did not run this.
- **`EffectZone$ Stack` cost statics on other cards.** The grep finds two: Liesa (now guarded) and Kaervek's Torch. Kaervek's is a `RaiseCost` with `ValidTarget`, which `costStaticUnread` already leaves open, and a raise read too low only opens an option.
- **Keyword grants other than `AffectedZone$ Stack`.** A grep for Continuous statics adding Convoke, Improvise, Delve, Affinity or Assist without `AffectedZone$ ... Stack` finds none. Effect cards (Archway of Innovation, Flockchaser Phantom) sit in the command zone, which the board scan walks, so their static sets `stackGrant`. I did not run this.
- **The `STACK_QUIET` list.** None of Cascade, Demonstrate, Storm, Lifelink, Deathtouch, Split second, Rebound, Ripple or Flash changes what a spell costs or how it is paid.
- **The `types()` parsing.** These are all of the `Produced$` forms the scripts use outside plain letter lists:
  - `Any`, `Combo Any`, `Combo AnyDifferent`. Each reads as the five colours, which is right: "any colour" excludes colourless.
  - `Chosen`, `ChosenColor`, `Combo <letter> Chosen`, `Combo Chosen`, `ColorID`, `ColorIdentity`, `NotedColors`. Each reads as all types.
  - Bare `Combo`. `types("")` gives -1, which reads as all.
  - `Special ...`. These make the board wild.

  No form reads as fewer types than the mana can be.
- **Sources outside the walked zones.** `V2Opt.sources` walks battlefield, graveyard, exile and command for every player, the seat's own hand, and the top of each library. I know of no mana ability that works from the stack or from deep in a library. A card that grants the seat a mana ability on an opponent's card (rare) would be in the walked zones.

#### Tried to break, could not

- **Round one's four boards** (Lamia, Altar of the Lost, Chief Engineer, Liesa) are now `V2CheckTest` cases. I did not rerun them; the coordinator reports 26 of 26 passing.
- **Commander tax plus the `castSA` hold.** Liesa is guarded, and I found no other card whose own cost static is stack-only.

#### Not done

- I did not search for mana abilities whose `canPlay()` or amount changes in the seat's favour inside a payment. One example would be a source untapped by a trigger that a mana ability itself sets off; I know of none that is not already made wild.
- I did not check `SetCost` (Trinisphere). It is read by the same `CostAdjustment` call, and a `SetCost` read high would only open an option, except through a face.
- I did not build an MDFC case.
- I did not rerun round one's cases at this commit.

## The third round as given

### Review of V2Check, third round (fork commit `46b42f2fb2`), 2026-12-18

#### Verdict

The face guard held on the one board I built against it, a foretold card face down in exile: the guard left it open as `face`. But the mana test is still unsound by a road no round had reached. A cost reduction whose amount is counted from the spell's targets is read with no targets, so the listing reads the cost too high and closes a spell the engine casts. I demonstrated this on two boards, Battlefield Thaumaturge and Hinata, Dawn-Crowned; Hinata is a commander.

#### Demonstrated

The test class is `V2CheckReview3Test.java` in this directory, and in the worktree. The command is the brief's mvn line with `-Dtest='V2CheckReview3Test'`, at `46b42f2fb2`. Result: `Tests run: 3, Failures: 2`, both on the last assertion (`b.shut` null), after the AI's cast succeeded and the land was asserted tapped. The face-guard case passed. Log: `r3b.log`.

1. **Battlefield Thaumaturge.**
   - The card's text: "Each instant and sorcery spell you cast costs {1} less to cast for each creature it targets."
   - Its script: `Amount$ ReduceCost | Relative$ True`, with `SVar:ReduceCost:TargetedObjectsDistinct$Valid Creature.inZoneBattlefield`.
   - Board: Thaumaturge, one Mountain, Lightning Strike ({1}{R}) in hand, Grizzly Bears for the opponent.
   - Listing: `shut=pay:count need=2 have=1 reach=1`.
   - Engine: `cast Lightning Strike ... at Grizzly Bears -> true stack=1`, and the Mountain is tapped.
2. **Hinata, Dawn-Crowned.**
   - The card's text: "Spells you cast cost {1} less to cast for each target they have."
   - Its script: `Amount$ X | Relative$ True`, with `X:TargetedObjectsDistinct$Amount`.
   - Board: Hinata, one Mountain, Lightning Strike in hand.
   - Listing: `shut=pay:count need=2 have=1`.
   - Engine: Strike is cast at the opponent with one Mountain, and the Mountain is tapped.

**Cause.** The engine asks for targets before it pays the cost (601.2c before 601.2f), and `CostAdjustment` counts the reduction from the targets the spell holds by then. The listing reads the cost with no targets chosen, and `costStaticUnread` (`V2Check.java`) leaves a cost static unread only when it has `UpTo`, `ValidTarget` or `UnlessValidTarget`. A static whose `Amount` SVar reads the targets (`Targeted...`, `TargetedByTarget...`) passes that test, is read at 0, and closes the option.

**Reach.** A grep of each ReduceCost's `Amount` SVar for `Target` finds Thaumaturge and Hinata. Not of This World reads its targets one SVar deeper (`CostReduction` to `CheckTgt:TargetedByTarget$...`); it is a self static, read by the same `CostAdjustment` call, so it is unsound the same way, though I did not run it.

**A suggested guard (not tested).** Leave a spell open when any cost static that applies to it has an `Amount`, followed through its SVars, that reads a target. Concretely: an SVar text containing `Targeted` or `TargetedBy`, or `Relative$ True` with a non-numeric amount. Its own statics are read in `unread`; the board's are scanned in `board` as `costWild`, beside `costStaticUnread`.

#### Argued (not run)

- **Not of This World** has the same cause, as above.
- **The face guard against the cast path.** `PlaySpellAbility.playSpellAbility` (`:80-125`) makes four writes before the cast:
  - `chooseOptionalAdditionalCosts`, which is the same `addOptionalCosts` road `V2Opt.variants` takes. The copy keeps `cardState`, so `getCardStateName()` is the face's.
  - `setSplitStateToPlayAbility`, which `otherFace` mirrors field for field.
  - `forceTurnFaceUp` for a face-down card. The face-down card's state is `FaceDown`, and the spell's state is `Original`, so `otherFace` is true; the foretell board confirms it.
  - The controller. `GameAction.changeZone` (`:215-245`) also sets `castFrom`, `castSA`, the state and the controller on the stack copy. It adds the casting keyword, and keeps `exiledWith` and `drawnThisTurn`.
- **The controller change is the only write the listing does not hold.** It matters only when the seat casts a card it does not control: an opponent's card cast from exile through a permission (Gonti, Thief of Sanity, etc.). A cost static or mana restriction reading `Card.YouCtrl` on the spell would then be read as the opponent's. A grep finds spell reductions with `YouCtrl` only on Thaumaturge (`Instant.YouCtrl,Sorcery.YouCtrl`), so that road closes nothing beyond finding 1. Most reductions test `Activator$ You`, which is held.
- **Counters do not stay with a card moved to the stack, by `StaticAbilityCountersRemain`.** A cost read from counters a card holds in exile would read differently on the stack. I know no reduction that reads its own spell's counters.
- **`SetCost`.** Trinisphere is the only script. Its `RaiseTo` makes the cost at least three, measured after X is set at its least, so the listing reads exactly the least the real cast can cost. It cannot close wrongly except through a face, which the guard now covers.
- **Alternative costs.** `Card.getAllPossibleAbilities` builds each alternative-cost spell as its own ability with its own pay cost, and the listing reads `sa.getPayCosts()` of that ability. I did not inspect one directly in this round; the foretell board returned `face` before the cost was read.
- **Mana sources that change in the seat's favour inside a payment.** I grepped every `TapsForMana`, `ManaAdded` and `ManaExpend` trigger whose effect names no mana; the board ignores those. Their effects (Forbidden Orchard's token, Storm Cauldron's bounce, Vorinclex, Treasure Nabber, Trailtracker Scout) are not mana abilities, so they use the stack and resolve after the cast. A mana ability with an untap or token sub-ability makes the board wild (`sub:<api>`, not in `QUIET`).
- **Zones.** `V2Opt.sources` walks every player's battlefield, graveyard, exile and command zone, the seat's hand, and each library's top card. That holds every place a mana ability can be activated from, that I know of.

#### Tried to break, could not

- **The face guard on a foretold card.** Board: Doomskar foretold face down in exile, Goblin Electromancer, two Plains. The listing left it open (`open=face`, state `Original`, current `FaceDown`). The AI then cast it with both Plains (test `foretoldCardIsReadFaceDown`, passes).
- **Changed characteristics in hidden or open zones that vanish on the stack.** I grepped Continuous statics with `AffectedZone` naming Hand, Graveyard, Exile, Command or Library that add types, colours or keywords. They add cast permissions (flashback, retrace, foretell, plot, unearth, encore, evoke, miracle), cycling, or a chosen type in the graveyard. A type that exists only in the graveyard could make a raise read wrongly, but only a raise on a creature type for a creature cast from the graveyard; I found no such pairing. Where such a type meets a mana restriction, it makes the option wrongly open only.

#### Not done

- I did not build an MDFC board. By reading, a back face has `getCardStateName() == Backside` while the card in hand is `Original`, so `otherFace` is true and the option is left open.
- I did not run Not of This World.
- I did not build a board for a spell cast from an opponent's exile.
- I did not inspect an alternative cost's `getPayCosts()` directly.

## The fourth round as given

### Review of V2Check, fourth round (fork commit `d92338f418`), 2026-12-18

#### Verdict

The new rule on counted amounts holds for what it covers, but the class it belongs to is still open. A cost static with a **numeric** amount whose **condition** (`CheckSVar`, `IsPresent`, `Condition`) reads what the cast changes is not covered by any guard. The cast can meet such a condition before the cost is read, by its own move to the stack or by the parts it pays first. I demonstrated one board: Wilt in the Heat, cast by flashback from the graveyard with Lier. The listing closes it as `pay:count`, and the stock AI casts it for {R}{W}.

The table below lists every step of the cast before the final mana cost and the targets. It has seven (c) rows, which `V2Check` neither reproduces nor guards. Only row C1 has a card, and that is the one demonstrated.

#### Demonstrated

The test class is `V2CheckReview4Test.java` in this directory, and in the worktree. The command is the brief's mvn line with `-Dtest='V2CheckReview4Test'`, at `d92338f418`. Result: `Tests run: 2, Failures: 1`. Log: `r4b.log`.

1. **Wilt in the Heat with Lier, Disciple of the Drowned.**
   - Wilt in the Heat ({2}{R}{W}) carries `ReduceCost | ValidCard$ Card.Self | Amount$ 2 | CheckSVar$ X`, with `X:Count$LeftGraveyardThisTurn Card.YouOwn`: "costs {2} less if one or more cards left your graveyard this turn".
   - Lier gives instants and sorceries in the graveyard flashback at their mana cost.
   - Board: Lier, a Mountain, a Plains, Wilt in the graveyard, and an opponent's Grizzly Bears.
   - Listing: `shut=pay:count need=4 have=2 reach=2`.
   - Engine: `cast Wilt in the Heat ... -> true stack=1`, and both lands are tapped.
   - By the rules this is right: the card moves to the stack (601.2a) before the total cost is set (601.2f), so it has left the graveyard by the time the cost is read.
   - Cause: `costStaticUnread` and `costCountedNow` look only at `Amount`. A numeric amount makes `counts(st)` false, so neither the board nor the host sees anything to leave unread, and `CostAdjustment.checkRequirement` evaluates `CheckSVar` with the card still in the graveyard.

The second test of the class passes. The listed flashback option of Lingering Souls holds its flashback cost, `{1}{B}`, in `getPayCosts()`; that answers the brief's alternative-cost question.

#### The table: what the cast sets before the final mana cost and the targets

The cast path is `PlaySpellAbility.playSpellAbility` (`forge-game/.../player/PlaySpellAbility.java:80-125`), then `playAbility` (`:585-740`). The mana is paid through `CostPayment.payCost` (`cost/CostPayment.java:136-176`) and `CostAdjustment`. The AI's path, `ComputerUtil.handlePlayingSpellAbility` (`forge-ai/.../ComputerUtil.java:91-151`), follows the same order.

Each row states three things: where in the code, what in a cost or a target count can read it, and how `V2Check` handles it. The handling is (a) it reproduces the step, (b) it leaves the option open, with the reason string, or (c) neither.

| # | Step | Where | What can read it | V2Check |
|---|---|---|---|---|
| 1 | The optional and alternative additional costs are chosen. | PlaySpellAbility.java:98, `chooseOptionalAdditionalCosts` :128-141 | Kicker counts, `Spell.Kicked`, and the cost parts themselves. | (a). `V2Opt.variants` lists every combination as its own option, the same `addOptionalCosts` road. Above 4 optional costs only none and all are listed (`optional_costs_capped`). The cap is a fault only if a middle combination is the one payable; that is a wrong closure in principle, (c) with no card. |
| 2 | The face is set: split, adventure, MDFC, bestow, prototype. | PlaySpellAbility.java:102, `Card.setSplitStateToPlayAbility` Card.java:7475 | Types, colours and mana value in `ValidCard`; protection against targets. | (b) `face` (pay) and `tgt_open:face`, at `46b42f2fb2`. |
| 3 | A face-down spell is turned face up. | PlaySpellAbility.java:115-117 (`flippedToCast`) | Same as row 2. | (b) `face`. The foretell board proves it (round 3). |
| 4 | Charm modes are chosen (and X before them when the charm announces it). | PlaySpellAbility.java:597-611, `CharmEffect.makeChoices` | Spree, Escalate and Tiered raise the cost; targets per mode. | Pay: (a). The bound reads the charm without modes, the least cost, and the mode costs are raises. Targets: (a) by the mode count. `ChoiceRestriction` is (b) `tgt_open:charm_restriction`, a computed `CharmNum` is (b) `tgt_open:computed`, and entwine and repeatable modes return open. |
| 5 | Splice onto Arcane. | PlaySpellAbility.java:613 | The spliced costs (raise only) and the spliced targets (more only). | Safe by direction. Splice is optional and only adds. |
| 6 | The card moves to the stack. | PlaySpellAbility.java:629, GameAction.java:215-245 | Everything listed in rows 6a to 6g. | See rows 6a to 6g. |
| 6a | The cast zone and the cast ability are set. | GameAction.java:233-234 | `wasCastFrom…`, `wasCast`, mana restrictions on them. | (a) since `295ee46cb5`: `pay0` holds both. |
| 6b | The controller becomes the caster. | GameAction.java:238 | `Card.YouCtrl` on the spell in a cost static's `ValidCard`, or in a mana restriction, for a card the seat casts from an opponent's ownership. | **(c).** No card found: the one spell reduction with `YouCtrl`, Battlefield Thaumaturge, is now unread for its `Relative` amount. |
| 6c | The casting keyword is kept on the stack copy. | GameAction.java:240-249 | A static reading the spell's flashback or escape. | (a). The listing's card still has the granted keyword in its zone. |
| 6d | Statics are rechecked: grants that work only on the stack apply, and grants that work only in hand or graveyard end. | GameAction.java, then `checkStaticAbilities` (also GameActionUtil.java:639) | Convoke, improvise, affinity, and types given on the stack. | (b) `stack:grant` for `AffectedZone$ Stack`. Grants that end on leaving a zone change only a cast permission (round 3 grep), so they are safe. |
| 6e | Counters do not follow to the stack (`StaticAbilityCountersRemain`). | GameAction.java:183-185, 254-256 | A cost reading the spell's own counters. | **(c).** No card found. |
| 6f | **The zone move is recorded in the game's history: the card left the graveyard, hand or exile this turn.** | GameAction `changeZone` | **A numeric cost static's `CheckSVar`/`IsPresent`/`Condition` reading `LeftGraveyardThisTurn`, `ThisTurnEntered`, or a count of the zone left.** | **(c). Demonstrated: Wilt in the Heat.** |
| 6g | The ability's text is changed. | PlaySpellAbility.java:630, `ability.changeText()` | Targets and amounts under a text-changing effect. | (c) in principle, rare. No card tried. |
| 7 | The paid hash and life paid are reset. | PlaySpellAbility.java:633-636 | `Paid` amounts. | (b) by `COST_READS` "Paid" for counted amounts. |
| 8 | Keyword costs are added: casualty, conspire, and others. | PlaySpellAbility.java:639, GameActionUtil.java:629- | Extra non-mana parts (raise only) and `optionalKeywordAmount`. | Safe by direction. They are not listed as options, so a cheaper road is never missed. |
| 9 | Mana conversion is applied: from the play permission, a granting static, `StaticAbilityManaConvert`, or `ManaConversion`. | PlaySpellAbility.java:647-671 | The types that pay each shard. | (b) `convert` (unread), `board:convert`. |
| 10 | A type is announced (`AnnounceType`). | PlaySpellAbility.java:680, :792- | A chosen type read by a cost static or a mana restriction. | (b) for counted amounts ("Chosen"). **(c)** for a `ValidCard` filter or a numeric condition reading the chosen type. No card found. |
| 11 | X and other values are announced. | PlaySpellAbility.java:742-789 | The X shard; an amount or condition reading X. | X is (a): it is read at its least. A card that sets X otherwise is (b) `x:card`; another announced value is (b) `announce`; X in a non-mana part is (b) `x:cost`; targets are (b) `tgt_open:x`. A numeric cost static with a `CheckSVar` on X is **(c)** (same class as 6f). No card found. |
| 12 | Restrictions, timing and legality after the stack move are checked. | PlaySpellAbility.java:681-684 | Not a cost. | Not applicable. |
| 13 | **Targets are chosen, with division and the targeting player.** | PlaySpellAbility.java:682, SpellAbility.java:2165-2205 | A cost static reading targets: `ValidTarget`, `Relative` amounts, `TargetedObjects…`. A numeric condition (`CheckSVar`) on a targeted count. | `ValidTarget`/`UnlessValidTarget`/`UpTo` are (b) `coststatic`. A counted amount is (b) `coststatic` by `COST_READS` "Target" and "Relative". A **numeric `CheckSVar` on targets is (c)**: none found in the `ReduceCost` grep (Professor Hojo reads other abilities). For the target count, the targeting player is (b) `tgt_open:chooser`, and a count reading another node is (b) `tgt_open:depends`. |
| 14 | Raises and commander tax are applied. | CostPayment.java:137, CostAdjustment.java:37-106 | Raises are read before any part is paid. | (a). The same call is made. A raise read high gives only a wrong open. |
| 15 | **The controller orders the parts and pays the non-mana ones before the mana.** | CostPayment.java:140-166 (`orderCosts`) | Reductions are read when the mana part is paid, after a sacrifice, discard, exile, tap or return the controller ordered first. | A counted reduction is (b) `coststatic:counted`; a non-mana part with an amount the cast sets is (b) `x:cost`. **A numeric reduction with a condition that a paid part meets is (c):** morbid (Grim Reaper's Sprint), delirium, threshold, "a creature card was put into your graveyard this turn" (Macabre Reconstruction), whenever the option itself sacrifices or discards. No board was built. |
| 16 | The reduction statics are chosen in order (`chooseSingleStaticAbility`). | CostAdjustment.java:230-234 | The result where two reductions interact (generic versus coloured, `MinMana`). | The listing takes the probe's order, the cast takes the model's. **(c)** in principle; no spell example found. |
| 17 | Pips to reduce, Power-up, offering, emerge. | CostAdjustment.java:225-249 | The mana cost. | Pips and Power-up are (a). Offering and emerge are (b) `keyword`. |
| 18 | `SetCost` (Trinisphere). | CostAdjustment.java:251-254, 433- | The total. | (a). The least cost is read, X at its least. |
| 19 | Assist, delve, convoke, improvise, `TapCreaturesForMana`, waterbend. | CostAdjustment.java:256-295 | The mana that is left. | (b) `keyword` on the host. A grant only on the stack is (b) `stack:grant`. |
| 20 | Mana is paid, with the spell on the stack, its cast zone and ability set, and its face set. | ComputerUtilMana / the human payer | `meetsManaRestrictions`. | (a) for cast zone and cast ability. Face is (b). The controller is (c), as in row 6b. |

#### Argued (not run)

- **Row 15 is the widest (c) row.** The option's own sacrifice or discard can meet a morbid, delirium or threshold condition of its own reduction, or of another card's. This happens before the mana is read, because the controller can order the mana part last. A guard: for every cost static that applies to the option, treat a `CheckSVar`, `IsPresent` or `Condition` the way a counted amount is treated now. That means leaving the option open (`coststatic:counted`) when the option has a part other than mana and tap, and leaving every spell from a non-hand zone open when the condition reads zone history (`LeftGraveyard`, `ThisTurnEntered`, `Count$Valid…Graveyard`).
- **Not of This World.** Its `Amount$ CostReduction` is `Count$Compare CheckTgt GE1.7.0`, which contains "Compare". So `costCountedNow` fails, and the host's options are (b) `coststatic`. I did not run it.
- **Hum of the Radix and Damping Sphere.** Hum's raise reads `Count$Valid Artifact.YouCtrl`. Raises are read at CostPayment.java:137, before any part is paid, so a sacrifice in the cost does not lower Hum's count in the cast. The listing and the cast agree. Damping Sphere reads "Cast" and is unread.
- **Casting a spell does not count itself in "spells cast this turn" before payment.** `MagicStack.add` (`zone/MagicStack.java:330-331`) adds it after payment, so "the second spell you cast each turn" (Highspire Bell Ringer, Alisaie) reads the same in the listing and the cast.

#### Tried to break, could not

- **The counted-amount rule.** I grepped every `RaiseCost` with a non-numeric amount. Those that pass `costCountedNow` are only Hum of the Radix (`Count$Valid Artifact.YouCtrl`) and Primitive Justice / Taste of Paradise (`Number$0`), and none counts less in the cast.
- **Reductions conditioned on the hand.** The `PresentZone$ Hand` reductions (Forceful Cultivator, Mothrider Cavalry, Saiba Syphoner) each exclude the card itself from the count, so the spell leaving the hand changes nothing.
- **Avatar of Woe's graveyard count** falls when it is cast from the graveyard, so the listing is cheaper, which is safe.
- **The alternative-cost option** holds its own cost (`{1}{B}` for Lingering Souls' flashback, run).

#### Not done

- I did not build a row-15 board: a morbid or delirium reduction met by the option's own sacrifice or discard. I found no single card whose cost both sacrifices and reduces on morbid in the time.
- I did not run Not of This World.
- I did not run a cast from an opponent's ownership (row 6b).
- I did not test the order of reduction statics (row 16).
- I did not study text-changing effects (row 6g).

## The fifth round as given

### Review of V2Check, fifth round (fork commit `15b16dd57b`), 2026-12-18

#### Verdict

The deny-by-default rule for cost statics held against what I tried, but the cost side is still open through a reduction that is not a static at all. An activated ability's own `ReduceCost$` parameter is read by `CostAdjustment.adjust` at `CostAdjustment.java:214-224`, and nothing in `V2Check` inspects it, so a reduction counted from the ability's targets is read at 0. I demonstrated one board, Raft Security Officer. The listing closes the ability as `pay:count`, and the stock AI then activates it with one Plains.

On the mana side I found no road that the stock payer uses and the check does not count. The table below has two (c) rows. Neither has a demonstrated board: one has a card that the stock payer refuses, the other has no card.

#### Demonstrated

The test class is `V2CheckReview5Test.java` in this directory, and in the worktree. The command is the brief's mvn line with `-Dtest='V2CheckReview5Test'`, at `15b16dd57b`. Result: `Tests run: 2, Failures: 1`. Log: `r5c.log`.

1. **Raft Security Officer.**
   - The card: "{2}, {T}: Tap target creature. This ability costs {1} less to activate if it targets a creature with power 3 or less."
   - Its script: `A:AB$ Tap | Cost$ 2 T | ValidTgts$ Creature | ReduceCost$ X`, with `SVar:X:AllTargeted$Valid Creature.powerLE3`.
   - Board: the Officer (not summoning sick), one Plains, an opponent's Grizzly Bears.
   - Listing: `shut=pay:count need=2 have=1 reach=1`.
   - Engine: `activate {2}, {T}: Tap target creature ... -> true stack=1`, and the Officer and the Plains are both tapped.
   - Cause: the test-mode `CostAdjustment.adjust(ManaCostBeingPaid…)` reads `sa.getParam("ReduceCost")` with `AbilityUtils.calculateAmount(host, amt, sa)`. With no targets set, `AllTargeted$…` is 0.
   - `unread` (`V2Check.java`, around line 960) has no rule for the ability's own `ReduceCost`/`ReduceAmount` or `RaiseCost` parameters. Its `Announce` and `x:cost` rules do not catch this case.
   - Reach: 50 `A:SP|AB` scripts carry `ReduceCost$` (45 with `X`, 2 with `Y`, 3 inline). I read the SVars of the first 40. Only Raft Security Officer reads a target. Esquire of the King, Razorlash Transmogrant and A-Sewer Crocodile read `Count$Compare`; I did not check whether what they compare moves with the cast. The rest read board counts (legendary creatures, graveyard cards, Domain, counters), and the cast leaves those alone, except where the ability's own non-mana parts change them.
   - Suggested guard (not tested): run the parameter through the same plain rule as a static. That is, leave the option open (`coststatic:param`) when `sa.hasParam("ReduceCost")` and its amount does not pass `costCountedNow`. Add `coststatic:counted` when the option also pays a part other than mana and tap.

#### The mana-side table

What the stock payer can spend: the floating pool, and the mana abilities it activates during the payment (`ComputerUtilMana.payManaCost`, `getAvailableManaSources`). Its mana abilities make mana through `AbilityManaPart.produceMana` and `ManaEffect`. Those go through `ProduceMana` replacement effects, and they fire `TapsForMana` and `ManaAdded` triggers, which resolve at once when they are mana abilities. The person's payer (`InputPayMana`, through `HumanPlay`) offers the same mana abilities of the same cards.

Each row gives where the road is, what `V2Check` does, and the verdict: (a) the check counts it, (b) the board goes wild or the option opens, with the reason string, (c) neither.

| # | How the seat can have a unit of mana | Where | V2Check | Verdict |
|---|---|---|---|---|
| 1 | Floating mana in the pool, with or without a restriction | `ManaPool`; V2Check.java:811-815 | Counted. A unit whose restriction fails is still counted unless `believed`. | (a) |
| 2 | Mana that stays in the pool (Upwelling, Kruphix, "until end of turn") | `ManaPool` | It is in the pool at the listing, so it is counted as row 1. | (a) |
| 3 | A mana ability of a card on the battlefield, graveyard, exile or command zone of any player, the seat's hand, or the top of a library | `V2Opt.sources`; `board` loop at V2Check.java:~255 | Read when `canPlay()` passes for the seat. | (a) |
| 4 | A mana ability another static grants (Cryptolith Rite, Chromatic Lantern, Earthcraft) | `Card.getManaAbilities` of the granted card | Read as row 3, because the granted ability is on the card. | (a) |
| 5 | A mana ability of an opponent's permanent the seat may activate (`AnyPlayer`) | Same walk | Read when `canPlay()` passes with the seat as activator. | (a) |
| 6 | **A mana ability whose `canPlay()` is false at the listing and true after the option's non-mana parts are paid** (a condition on the graveyard or on the board) | `CostPayment.payCost` `orderCosts` (person); `payComputerCosts` (AI) | Not counted. The ability is no source. | **(c), latent.** Board: Lys Alana Dignitary ("Activate only if there is an Elf card in your graveyard") with Natural Order sacrificing Elvish Visionary. The listing closes Natural Order (`need=4 have=2`). The stock AI also refuses the cast (test passes as held). By the rules the closure is right: 601.2g activates mana abilities before 601.2h pays the costs. The person's path lets the payer order the parts, so the engine might accept it there; I did not run that path. |
| 7 | A mana ability whose condition is met by the cast's own move to the stack | Same | Not counted. | (c) in principle, no card. No `A:AB$ Mana` condition in the scripts reads the stack or the cast (grep of `CheckSVar`, `IsPresent`, `Activation`, `Condition` on mana abilities). |
| 8 | A fixed amount (`Amount$ n`) of a fixed list of types (`Produced$ W U`, `Combo W U`, `C`) | `source()` and `types()` | Each unit is given its exact types. | (a) |
| 9 | `Any`, `Combo Any`, `Combo AnyDifferent` | `source()` masks | Each unit may be any colour, which is right, since these never make colourless. | (a) |
| 10 | `Chosen`, `ChosenColor`, `Combo <c> Chosen`, `ColorID`, `ColorIdentity`, `NotedColors`, a reflected ability, `Produced` null, bare `Combo` | `source()` | Every type. | (a), and over-generous. |
| 11 | `Special …`, `Each` | `source()` | Wild `amount`. | (b) |
| 12 | A computed amount read now (`countedNow`: `Count$Valid`, `CardPower`, `CardCounters.`, `Devotion.`, `Domain`, `UrzaLands`) | `source()` | Read now, but only on a board where no source's cost or effect and no cost of the option can raise it (`amount:moved`, `amount:cost`). Any other amount is wild `amount`. | (a)/(b). The cast's move to the stack lowers a hand or graveyard count, and none of these read the hand or graveyard. |
| 13 | A mana ability whose cost is a tap, an untap, mana, a sacrifice, life, energy, or removing the source's counters | `source()` `times` | Activations are bounded by what each cost allows. Any other part is wild `cost:<part>`, a cost with no bound is wild `cost:free`, and X or Phyrexian in the ability's cost is wild. | (a)/(b) |
| 14 | A mana ability whose activation cost holds a monocoloured hybrid `{2/X}` | `s.costs += m.getCMC()` (V2Check.java:538) | Costed at its mana value (2), where one coloured unit pays it. This reads the source's net mana low and can drop it in the fixpoint. | **(c), no card.** A grep of mana abilities whose cost has `n/X` finds only `n/` in a sacrifice phrase (Bolg's Company, Skirk Prospector, A-Spell Satchel), which is not hybrid. |
| 15 | Two or more tap abilities of one card | The host grouping | One is counted, the largest; each unit's types are the union over the abilities. | (a) |
| 16 | A source that costs mana, paid by other sources | The fixpoint (V2Check.java:876-) | It is dropped only when everything else cannot pay its mana value. A cost reduction in play sets every source's cost to 0. | (a), except row 14. |
| 17 | Mana added when a permanent is tapped for mana (Mana Flare, Heartbeat of Spring, an aura on a land) | `TapsForMana` triggers; `tapExtra` | `DB$ Mana` or `ManaReflected` with a number amount are counted as `extra`. Any other form is wild `trigger`. A trigger whose effect names no mana is ignored; those effects (tokens, bounce, control, pump) are not mana abilities and resolve after the cast. | (a)/(b) |
| 18 | `ManaAdded`/`ManaExpend` triggers that add mana | Board scan | Wild `trigger`. | (b) |
| 19 | A replacement of produced mana (Contamination, a doubler) | Board scan | Wild `replace`. | (b) |
| 20 | Mana converted or spent as though of another colour (Celestial Dawn, Chromatic Orrery, a play permission) | Board scan and `unread` | Wild `convert`, or the option open as `convert`. | (b) |
| 21 | Mana from the option's own cost (`CostAddMana`) or a source it untaps (`CostUntapType`) | `unread` | Open `cost:mana`. | (b) |
| 22 | Mana from paying the option's other parts (convoke, improvise, delve, waterbend, assist) | `unread`, `stack:grant` | Open `keyword` or `stack:grant`. | (b) |
| 23 | Mana from a mana ability whose effect also untaps, makes a source, or does another thing | `source()` sub-ability walk | Anything not in `QUIET` is wild `sub:<api>`. | (b) |
| 24 | Snow mana for a `{S}` shard | `covers` | Any unit pays `{S}`. | (a), over-generous. |
| 25 | Restricted mana from a source (`RestrictValid`) | `meetsManaRestrictions` plus `believed` | Counted unless the restriction fails and is plain. The cast zone and cast ability are held. | (a) |
| 26 | A Phyrexian shard paid with life, or a part paid with life by a keyword (K'rrik) | `pay1`; board `lifeformana` | The shard is dropped from the need; the keyword makes the board wild. | (a)/(b) |
| 27 | The option's own card tapped for mana when the option taps it as a cost | `use[i]` | Not counted, which is right. | (a) |

#### Argued (not run)

- **The plain rule's parameters.** I read the whitelisted keys: `Type`, `Cost`, `Color`, `IgnoreGeneric`, `ForEachShard`, `RaiseTo`, `PlayerTurn` and `Phases`. Each reads the ability's kind, the shards printed in the cost, or the turn and phase. The cast does not change any of these between the play test and the mana read; turn and phase do not move inside a cast.
- **The plain rule's words.** The `PLAIN_WORDS` and type words the cast could move are `Self` (read on the host as the host is, the face held open), `Other`, `token`, `IsCommander`, `Historic` and the subtypes. None of them changes with the cast except through a face or the controller, and both of those are open now (`face`, `controller`).
- **The `board` skip of `Card.Self` statics.** A `ValidCard$ Card.Self` static changes only its own card's cost, so skipping it on a card that is not a mana source loses nothing. That card's options read it in `unread`.
- **Statics the board scan does not visit.** The scan walks Battlefield, Command, Stack, Graveyard, Exile and Hand, which holds emblems and effect cards in the command zone. `CostAdjustment` itself reads only Battlefield, Stack, Command and the host (`:65-70`, `:192-197`), so nothing the scan misses can apply.
- **Reductions that are not statics.** Besides `ReduceCost$` on the ability (the finding), there are `RaiseCost$` on the ability (raise only, safe), `PowerUp` (read), and `getPipsToReduce` (read). Undaunted, affinity and the like are statics generated from the keyword, so the rule above covers them.
- **Rows 16 and 1 of round 4.** For the order of reduction statics, I found no spell with two interacting reductions; `MinMana` appears only on ability reductions. For the cap of four optional costs, I found no card with five or more optional costs where a middle combination would be the payable one.

#### Tried to break, could not

- **Lys Alana Dignitary with Natural Order** (row 6): the listing and the stock payer agree that the cast cannot be paid. The test records this and passes.
- **Every `A:AB$ Mana` condition.** Of the conditions `CheckSVar`, `IsPresent`, `Activation`, `Condition` and `ActivationLimit`, none reads the stack or the spell. Only Lys Alana Dignitary and Abyssal Lotus read the graveyard, which is row 6.
- **Every `Produced$` form** (round 2): none reads as fewer types than the mana can be.

#### Not done

- I did not run the person's payment path (`PlaySpellAbility` with `orderCosts` and `InputPayMana`) for row 6.
- I did not check what the `Count$Compare` reductions on ability parameters compare (Esquire of the King, Razorlash Transmogrant, A-Sewer Crocodile).
- I did not run a source with a hybrid activation cost (row 14); I found no card.

## The sixth round as given

### Review of V2Check, sixth round (fork commit `de84a1bdb7`), 2026-12-18

#### Verdict

I found no break of the target test, and none of a reduction the ability makes itself beyond the `ReduceCost$` parameter now guarded. Nothing is demonstrated this round.

The target test reads what the engine reads: `getMinTargets` against `getNumCandidates` for every node of the chain, and `CharmEffect.makePossibleOptions` for modes. The engine does the same, with the same calls, and asks every node of the chain for its targets at the cast. Every target-side difference between the listing and the cast that I could find either makes the listing open more than the engine allows, which is a cost and not a fault, or is guarded. The table has three (c) rows, each without a card.

#### Demonstrated

None.

The test class `V2CheckReview6Test.java` holds two probes that pass (log `r6a.log`):
- **Rushing River**, a kicker that counts its least number of targets. Both variants are left open with one nonland permanent on the board. The kicked one is wrongly open: it needs two targets, so the engine will refuse it. That is the safe direction.
- **Izzet Charm** with nothing to target. It is left open, because its draw mode needs no target.

#### Item 1: reductions the ability makes itself

These are what `CostAdjustment.adjust` (both overloads), `CostPartMana.getManaCostFor`, the `Cost` built from `Cost$`, `GameActionUtil` and `PlaySpellAbility` can lower without a static:
- **`sa.getParam("ReduceCost"/"ReduceAmount")`** (`CostAdjustment.java:214-224`). Guarded (`coststatic:param`) when the amount is not a number. Foretell writes a numeric `ReduceCost` on its alternative ability (`GameActionUtil.java:234`); it is read the same in the listing and the cast.
- **`sa.getPipsToReduce()`** (`CostAdjustment.java:238-242`). It is filled only by `addOptionalCost` (`SpellAbility.java:597-604`), from an optional cost's pip. Those optional costs are the `ReduceColor` optional-cost statics (`GameActionUtil.java:455-480`), and `V2Opt.variants` lists them as options, so the read is (a).
- **Power-up** (`CostAdjustment.java:225-228`): it reads `host.enteredThisTurn()`, which the cast does not change. (a).
- **`CostPartMana.getManaCostFor`** (`:127-160`). The exiled creature's cost and the enchanted creature's cost are *added* to the mana, so reading without them only opens. "Pay any number of times" (`NumTimes`) reads 0 as `nocost`, which opens.
- **`PlayEffect`'s `ReduceCost`** (`PlayEffect.java:414`) is put on a spell cast during a resolution, never at a priority listing.
- **A `Cost$` with an SVar X**: an X not set by `Count$xPaid` opens as `x:card`.

I found no other parameter, SVar or keyword through which the ability itself, and not a static, lowers its mana cost by something the cast sets.

#### The target table

These are the engine's roads at a cast:
- `PlaySpellAbility.playAbility`. Modes are chosen at `:597-611`, before the move to the stack. Then the card moves (`:629`), splice is added (`:613`), and the keyword costs (`:639`). `setupTargets` runs at `:682`, before any cost is paid (`:688`).
- `SpellAbility.setupTargets` (`:2165-2205`) asks every node of the `getSubAbility` chain that uses targeting. It has no skip for a condition or an optional node, and it checks `MustTarget`.
- `TargetSelection.chooseTargets` (`forge-gui`, `:71-126`), on the person's road, cancels when it has fewer candidates than `getMinTargets` and too few targets chosen, and accepts a mandatory node with no candidates when its least is 0.
- On the AI's road, `ComputerUtil.handlePlayingSpellAbility` (`:104`) checks `hasLegalTargeting`, or, when a consumer chooses the targets, `isTargetNumberValid` (`:145-151`).
- Candidates are judged by `SpellAbility.canTarget` (`:1410-1621`) and `TargetRestrictions.getAllCandidates`/`getNumCandidates` (`:563-602`).

The verdicts are (a) the test counts as the engine does, (b) the test opens, with its reason, and (c) neither.

| # | Way a cast can stand with a count the listing read too low | Where | Test | Verdict |
|---|---|---|---|---|
| 1 | A node the engine does not ask at the cast (a condition, `Optional`) | `setupTargets` asks every node | Every node is counted. | (a). The engine has no such skip. |
| 2 | `TargetMin$ 0`, "up to" | `TargetSelection.java:83,122` | `min <= 0` is never closed. | (a) |
| 3 | A least counted from the cast: X, kicker (`Count$Kicked`), gift, teamwork, `OneEach`, `TargetsNum`, an additional cost paid N times | `getMinTargets` reads `TargetMin` with `calculateAmount` (`TargetRestrictions.java:334`) | A non-numeric `TargetMin` opens (`tgt_open:computed`). X in any cost part, or an `Announce`, opens (`tgt_open:x`). | (b). A survey: 104 `X`, 20 `Count$Kicked`, 9 `PromisedGift`, and others, all non-numeric. |
| 4 | A node asked only on resolution (generic choices, immediate or delayed triggers, `Repeat`) | Not in the `getSubAbility` chain, or not targeting | Not counted, as the engine does not count it either. | (a) |
| 5 | `DividedAsYouChoose` | `TargetSelection.java:92` | The least is read from `TargetMin`, as the engine reads it. | (a) |
| 6 | Candidates on the stack (spells, activated and triggered abilities) | `getNumCandidates` `:565-574` | The same call. It counts a stack card twice (its own TODO), which only opens. | (a) |
| 7 | Players | `getAllCandidates` `:583-587` | The same call. | (a) |
| 8 | Cards in hidden or other zones (`TgtZone`) | `getAllCandidates` `:595-599` and `canTarget` `:1612-1616` | The same call. | (a) |
| 9 | The spell itself | `canTarget` `:1418` (115.5) | It is excluded in both, since the host is the same object in the listing. | (a) |
| 10 | A target made legal by the card's move to the stack, which leaves its zone and has the statics rechecked | `GameAction.changeZone`, `checkStaticAbilities` | The count is taken with the card where it is. Leaving a hand, graveyard or exile only takes a candidate away. Grants on the stack open the mana test (`stack:grant`), not the target test. | **(c), no card.** I found no hexproof, shroud or protection, and no target filter, that turns on when a card leaves the caster's hand or graveyard. |
| 11 | A target made legal by a cost paid first | Costs are paid after `setupTargets` | Not applicable. | (a) |
| 12 | Protection, hexproof or shroud read against the host's characteristics | `canBeTargetedBy(sa)` | Read with the card as it lies. A face opens (`tgt_open:face`, round 3), a controller change opens (`tgt_open:controller`), and changed text opens (`tgt_open:text`). | (a)/(b) |
| 13 | Hexproof read for the wrong player | `canTarget` uses `getActivatingPlayer()`; the listing sets the seat | The same. | (a) |
| 14 | **A target filter (`ValidTgts`, `TargetType`) that reads the host's cast: `castSA`, `castFrom`, or kicker through `getCastSA()`** | `canTarget` `:1603-1609` | `targets()` does not hold `castFrom`/`castSA` on the host, as `pay0` does. Every `wasCast…` filter I found reads the *target's* cast (Laquatus's Disdain, Errant Street Artist, Cycle of Life), not the host's. Kicker filters read `Count$xPaid` (Thieving Skydiver, guarded). | **(c), no card.** |
| 15 | A filter or count that reads another node's targets (`TargetsWith…`, `MaxTotalTarget…`, `TargetUnique`, different, same or equal properties) | `canTarget` `:1425-1600` | `DEPENDS` opens (`tgt_open:depends`). The rest only narrow a later node at the cast, so the listing's count is at least the engine's. | (a)/(b) |
| 16 | A filter on a chosen type or number (`AnnounceType`, `ChosenType`) | `PlaySpellAbility` `announceType` `:680` | Not opened. Of the `AnnounceType` spells, Selective Snare carries X (guarded), Aphetto Dredging has `TargetMin$ 0`, and Liquid Fire targets "Creature". Activated abilities reading `ChosenType` read a type chosen as the permanent entered, which the cast does not set. | **(c), no card.** A spell with `AnnounceType` and a required `ChosenType` target and no X would be closed by a stale or empty chosen type. |
| 17 | A targeting player other than the activator | `setupTargets` `:2174-2178` | Opens (`tgt_open:chooser`). | (b) |
| 18 | Charm: a mode is illegal when its own node needs targets and has none | `CharmEffect.makePossibleOptions` `:39-50` | The same test, word for word (`charm`). | (a) |
| 19 | Charm: the number chosen (`CharmNum`, `MinCharmNum`) | `makeChoices` `:242-251` | The same, and computed numbers open (`tgt_open:computed`). | (a)/(b) |
| 20 | Charm: entwine, repeated modes, `ChoiceRestriction`, a copy | `makeChoices` `:233-236` | Opens (null, or `tgt_open:charm_restriction`). | (b) |
| 21 | Charm: a mode whose target is on a sub-node of the mode | `makePossibleOptions` reads only the mode's node | Same as the engine; such a mode counts as choosable in both, so the listing only opens more. | (a) |
| 22 | Charm modes chosen before the move (person) or after it (AI) | `PlaySpellAbility.java:606` and `ComputerUtil.java:140` | Read with the card where it is, which matches the person's road. The AI's road reads after the move, and only row 10 could differ. | (a), and row 10 |
| 23 | Spree, escalate, tiered, strive | Mode costs and extra targets | Raises and extra targets only open. | (a) |
| 24 | Random targets | `TargetSelection.java:128-140` | The least is read from `TargetMin`. | (a) |
| 25 | Splice, casualty, conspire | `:613`, `:639` | These only add targets or costs. | (a), safe |
| 26 | Targets left on the ability by an earlier cast | — | Opens (`tgt_open:stale`). | (b) |
| 27 | `MustTarget` statics | `setupTargets` `:2202` | They only refuse more casts, so the listing only opens more. | (a) |

#### Argued (not run)

- **Row 10** would need a permanent whose hexproof, shroud or protection depends on the caster's hand, graveyard, or the count of spells on the stack. Such a static is rechecked at the move to the stack (`GameAction.changeZone` ends with the statics' update). The candidate on the stack would then be legal, while the listing counted it illegal. I know no such card in the pool.
- **Row 14** is a hole by construction. `pay0` holds the cast zone and cast ability on the host, and `targets()` does not. A filter that read the host's `wasCastFrom…` or its kicker through `getCastSA()` would be read as uncast. No script I found does this; the guarded `TargetMin` road is the only kicker read.
- **Row 16:** a type announced at the cast is not on the card until the cast sets it. A required target filtered by `ChosenType` would be read against the last type or none. Only Selective Snare does this, and its X opens it.

#### Tried to break, could not

- Rushing River and Izzet Charm, run as above.
- The `TargetMin` survey: 1518 `0`, 120 `2`, 109 `1`, 104 `X`, 14 `Y`, 5 `OneEach`, and a handful of others. Every non-numeric least opens.
- The `ValidTgts` filters reading another node, a choice or a trigger (`TargetedOrController`, `ChosenType`, `Triggered…`). The `TargetedOrController` ones are all `TargetMin$ 0`, and the `Triggered…` ones are triggers, not listed at priority.
- Kicker cards whose target filter reads an SVar: Thieving Skydiver (`Count$xPaid`, guarded) and Vodalian Mindsinger (a trigger).

#### Not done

- I did not run the person's road (`TargetSelection`).
- I did not build a board for rows 10, 14 or 16; I found no card for any of them.
