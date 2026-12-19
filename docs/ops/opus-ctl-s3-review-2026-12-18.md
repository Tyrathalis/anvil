# An Opus instance's review of stage 3 of v2's controller and the commits around it (2026-12-18)

Reviewed: the fork branch `v2-build1` at `6144947532`, the six commits `5a27ed26e5..6144947532` with stage 3 (`14d6f64a05`) at the centre. The earlier review ([opus-ctl-proof-review-2026-12-18.md](opus-ctl-proof-review-2026-12-18.md)) read the branch at `5a27ed26e5`, so these six had no independent read. The payability session started it 12-18 at the user's word as a background session, briefed to break the commits and not to hold work up. It ran about 85 minutes, read and built in a worktree of its own (`../forge-s3-review`, detached at `6144947532`, with one untracked test), and played 24 plain games on four JVMs at the most. It committed and pushed nothing and edited no tracked file. Its files are under `data/runs/opus-2026-12-18-ctl-s3/`. The review below is as it was given, with its headings set two levels down.

**Verdict as given:** one claim of stage 3 is broken and one ask is wider than the rules allow. Every triggered ability the model's seat controls resolves inside one call into the heuristic, so every choice made while it resolves is the heuristic's, with no ask written and no counter for it. `chooseSpellAbilitiesForEffect` is asked as 0 to `num` picks where the rules take exactly `num`. `orderCosts` is a decision with traffic on the model's seat and is counted as coverage. The undo's two later changes, the one road into the heuristic, the counter classes, the forced asks, the frame checker's folds and the fixed stops were not broken.

**The session's reading:** every demonstrated point holds, and each count was read again from the proof's frames. Two points are fixed in the fork (`c058849916`) and one in the proof's report; the rest are routed in the registry. The first finding is the one that matters: the reference doc named `playSpellAbilityNoStack` as a procedure still to build and did not say that the seat's choices inside its own triggers are therefore the heuristic's and uncounted. It says so now, and the work is `O-165`, with interface version 5.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| D1. The seat's own triggers and replacements resolve as the heuristic's, whole, with no ask and no counter inside | `WrappedAbility.resolve` ends in `getController().playSpellAbilityNoStack`, and `V2Base.playSpellAbilityNoStack` is one `stock(...)` call, which installs the heuristic's controller for its length. The end records of the pin's proof (`cp-ctl-s3c-inject-20261218-180618`, 240 games) were summed again | Holds. 2,275 `stock:playSpellAbilityNoStack`, 1,317 `stock:orderAndPlaySimultaneousSa` and 188 `stock:playTrigger` on the model's seat, as the review has them. Not fixed here: [v2-controller.md](../design/v2-controller.md) now says it plainly, and `O-165` holds the work (the engine's own procedure with the seat's controller left in place, and a count of each callback reached inside a stock call) |
| D2. `chooseSpellAbilitiesForEffect` is asked as 0 to `num` | `V2Asks.chooseSpellAbilitiesForEffect` passed `0, num`; `PlayerControllerHuman` asks `num, num` | Holds. Fixed in `c058849916`: the ask is `num` to `num`, cut to the options there are. `V2ControllerTest.aChoiceAmongAbilitiesIsAskedForExactlyItsNumber` is the review's case, Tireless Provisioner's choice of token |
| D3. `orderCosts` has traffic on the model's seat and is counted as coverage | The same end records | Holds: 6,456 `coverage:orderCosts(List)` in 240 games. Not fixed here: the catalogue's row is part of the frozen interface, so it moves at version 5 (`O-166`) |
| A1. A refused attack leaves empty attacking bands in the combat | By reading, as the review did | Taken as argued, and not run. Routed (`O-167`) |
| A2. No injection lands inside an ask the model answers, and an action that stands after a throw was injected is refused silently | `scripts/b1_ctl_proof_report.py` printed the top 30 places only | Holds. The report now lists every action that stood after an injection landed, and one that stood after a throw misses the bar. On the pin's proof the count is 0 and the bar is met, as the review read it. The injection inside an ask is routed (`O-167`) |
| A3. The number cut writes a recorded answer above it clamped, and narrows the model's ask | `V2Asks.number` | Holds as written, and `number_outside` is 0 in the proof. The payability check now bounds a keyword cost's count by what the seat's mana leaves, ahead of the cut (`number_bound`). The cut itself and the range of `assignCombatDamage` go with version 5 (`O-166`) |
| A4. `HashTables.hold`: the release is not in a `finally`, and a comment sits above the wrong method | `GameMemento.java` | Holds. Fixed in `c058849916`. A treeified bin stays as the review has it: the restore would report it and the game would void |
| A5. `Card.cp2card` is sound within a game | Not checked again | Taken as given |
| A6. The review's first build ran `mvn install` and wrote the pin's modules into `~/.m2` | Not checked | The project's scripts build with `-am` and are not affected. A single-module build without `-am` would resolve the pin's modules from `~/.m2`; the user is told |

## The review as given

### Review of stage 3 of v2's controller and the five commits around it (2026-12-18)

Reviewed: the fork branch `v2-build1` at `6144947532` (Tyrathalis/forge), the six commits `5a27ed26e5..6144947532`, with stage 3 (`14d6f64a05`) as the centre. I read the code in my own worktree, `../forge-s3-review`, detached at `6144947532`. I ran games with the commit's own jar, `data/runs/m14-b1/forge-b1-ctl-s3c.jar`, from that worktree. I spent about 85 minutes, over the hour I was given. I committed and pushed nothing, and I edited no tracked file of the Anvil repo. Everything I wrote is in `data/runs/opus-2026-12-18-ctl-s3/`.

#### Verdict

I broke one claim of stage 3 and found one ask that is wider than the rules allow. The broken claim is the most serious finding. Every triggered ability the model's seat controls resolves inside one heuristic call, `stock:playSpellAbilityNoStack`. So every choice made while one of those triggers resolves is the heuristic's: the card chosen, the token chosen, a scry, a search, a sacrifice. The frame writes no ask for these choices, and no counter names them. The 240-game proof holds 2,275 such resolutions on the model's seat. The reference doc lists `playSpellAbilityNoStack` as a procedure still to build, but it does not say what follows from that. The claim that the seat answers "scry and surveil, a choice of one or several cards, discards and sacrifices an effect asks for" holds only outside the seat's own triggers.

The wider ask is `chooseSpellAbilitiesForEffect`. It is asked as 0 to *num* picks where the rules and the engine's person controller take exactly *num*, and an answer of none makes the effect do nothing. A third finding is that `orderCosts` is a real decision with heavy traffic on the model's seat (6,456 calls in 240 games), but it is counted as `coverage:`. So the tripwire does not list it as left to build.

I did not break these: the undo's two later changes (`Card.cp2card`, `HashTables.hold`), `V2Base.stock`'s install and restore, the counter classes against the catalogue, the count of legal answers behind a forced ask, the frame checker's two folds, and `V2Stops`.

#### Demonstrated

##### D1. The seat's own triggers resolve as the heuristic's, whole, with no ask and no counter for the choices inside

**Cause.** `WrappedAbility.resolve` ends with `getActivatingPlayer().getController().playSpellAbilityNoStack(sa, false)` (`forge-game/src/main/java/forge/game/trigger/WrappedAbility.java:436`). For the model's seat, that call is `V2Base.playSpellAbilityNoStack`, which runs `stock(...)`. `stock` installs `PlayerControllerAi` as the player's controller for the length of the call (`V2Controller.java:196-222`). The whole effect then resolves with the heuristic as the seat's controller:

- every `chooseCardsForEffect`, `chooseSingleEntityForEffect`, `chooseSpellAbilitiesForEffect`, `arrangeForScry`, `choosePermanentsToSacrifice`, a search, and so on, reaches `PlayerControllerAi` and not `V2Controller`;
- no ask is written, because `PlayerControllerAi` is not the recorder;
- nothing is counted beyond one `stock:playSpellAbilityNoStack`;
- the engine takes the AI's branch at each `isAI()` site while the call runs.

Replacement effects (`ReplacementHandler.java:445`) and the other callers of `playSpellAbilityNoStack` (`Player.java:3206`, `3227`; `GameAction.java:2619`) take the same road. The seat answers the optional "may" of a trigger itself, because `confirmTrigger` is called on the seat's controller before the stock call (`WrappedAbility.java:431`). Everything after that "may" is the heuristic's.

**What I ran.** `V2ReviewTest` in my worktree (copied to `data/runs/opus-2026-12-18-ctl-s3/V2ReviewTest.java`). The test puts Tireless Provisioner on the battlefield and gives its controller a `V2Controller` whose answerer logs every ask it is put. It then puts a Forest onto the battlefield and plays the engine's loop until the landfall trigger has resolved. A subclass logs every `stock` entry. The command:

```
cd ../forge-s3-review && DISPLAY=:0 XAUTHORITY=... ~/.local/opt/maven/bin/mvn -o -q -P windows-linux -pl forge-gui-desktop -am test -Dtest=V2ReviewTest -Dsurefire.failIfNoSpecifiedTests=false -DfailIfNoTests=false
```

**Result** (`test6.log`):

```
[review]   stock orderAndPlaySimultaneousSa(List)
[review]   stock orderAndPlaySimultaneousSa(List) returned; tokens now 0
[review]   step 1 stack=1 ...
[review]   stock playSpellAbilityNoStack(SpellAbility,boolean)
[review]   stock playSpellAbilityNoStack(SpellAbility,boolean) returned; tokens now 1
[review] v2=true asks:
                                   <- the answerer was put no ask
[review]   bf Treasure Token token=true    <- the heuristic's choice (AILogic FoodOrTreasure)
```

`V2Controller.chooseSpellAbilitiesForEffect` was never called. The Treasure was the heuristic's choice, made inside the stock call.

**Size.** The proof's inject arm (`cp-ctl-s3c-inject-20261218-180618`, 240 games, model on seat 0) ends with these totals on the model's seat:

- `stock:playSpellAbilityNoStack` 2,275;
- `stock:orderAndPlaySimultaneousSa` 1,317;
- `stock:playTrigger` 188.

In my 20 games with the model on the Provisioner deck (`csa2/`), the entries ran from 3 to 51 a game. The seat had Provisioner on the battlefield in 2 of them and was never asked the landfall choice.

**Why it matters.**

- **The tripwire undercounts.** `stock:` is the tripwire of contracts 2.2.11 and the list of what is left to build. It counts the resolution as one entry and none of the decisions in it.
- **The frames lack these decisions.** A store fitted from these frames has none of the decisions inside the seat's triggers, and nothing in the frame marks the gap. The seat's next observation shows the result, for example a Treasure, with no ask behind it.
- **The heuristic reads hidden information here.** Some of these decisions are rows marked `stock_reads_hidden` in the catalogue. Inside this road, the heuristic reads hidden cards for the model's seat, uncounted.

**What would close it.** `playSpellAbilityNoStack` and `playTrigger` should run the engine's own procedure with the seat's controller left in place (for a person, `PlaySpellAbility.playSpellAbilityNoStack(controller, player, sa, ...)`). They should hand only the parts with no ask yet to the heuristic, and count each callback reached inside. Until then, the reference doc should say plainly that the seat's trigger and replacement resolutions are the heuristic's, whole. A counter should also name each decision callback reached while `stockDepth > 0`, for example `inside:<outer>:<callback>`, so that the tripwire sees them.

##### D2. `chooseSpellAbilitiesForEffect` offers the empty answer and every count below `num`; the rules take exactly `num`

**Cause.** `V2Asks.chooseSpellAbilitiesForEffect` asks `abilities(..., "set", ..., 0, num, ...)` (`V2Asks.java:820-827`), so the least count is 0. The engine's person controller asks `getGui().getChoices(title, num, num, ...)`, exactly `num` (`PlayerControllerHuman.java:739`). `ChooseGenericEffect` (`ChooseGenericEffect.java:100-133`) resolves each chosen ability. On an empty answer it resolves the fallback, or nothing.

**What I ran.** `V2ReviewTest.theAskItselfOffersTheEmptyAnswer` calls the seat's `chooseSpellAbilitiesForEffect` with Tireless Provisioner's two choices and `num` 1. The answerer gives each ask its least count. The result (`test6.log`):

```
[review] direct: choices=2 got=[] asks:
chooseSpellAbilitiesForEffect(List,SpellAbility,String,int,Map) form=set min=0 max=1 opts=2
java.lang.AssertionError: the rules make the seat choose one of the two expected:<1> but was:<0>
```

The proof's frames write the same ask as `"form":"set","min":0,"max":1` (worker `inv-0003`, ask `s` 290). In the proof only the heuristic's seat reached the ask, 49 times, and it always picked one.

**Reach.** Inside the seat's own triggers, D1 hides this ask. Outside them it is live:

- a generic choice on a spell or an activated ability the seat plays;
- a "choose one" an opponent's effect puts to the seat, such as the punisher choices of `ChooseGenericEffect` and `VillainousChoiceEffect`. There the empty answer lets the seat take none of the punishments.

The random answerer takes the empty answer one time in three at a two-option ask.

**Fix.** Set min = max = min(num, the number of options after the merge).

##### D3. `orderCosts` has traffic on the model's seat and is counted as coverage

**Cause.** The catalogue marks `orderCosts(List)` `unenumerated` (`callbacks.yaml:139`), and `V2Controller.UNENUMERATED` counts it as `coverage:`. The record's claim that no unenumerated callback has traffic (`m14-running-record.md:82`) was measured on heuristic seats. The model's seat takes the person's cast procedure, which asks the order in which a cost's parts are paid (rule 601.2h) on every cost of more than one part.

**Count.** The proof's inject arm holds `coverage:orderCosts(List)` 6,456 times in 240 games. My 20 games hold 2 to 131 a game. The proof also injects at this callback: 96 throws, and 741 refusals at the end of an action that went through it.

**Why it matters.** Contracts 2.2.7 makes coverage a callback with no traffic, the same in every arm. This one is a decision of the seat, made by the heuristic, outside the tripwire. The catalogue row should become an `order` ask, or at least a `procedure` counted under `stock:`. I checked the other 18 `unenumerated` rows only through the same end records: none of them has traffic in the proof.

#### Argued (not run)

##### A1. A refused attack leaves empty attacking bands in the combat

`V2Asks.declareAttackers` takes a refused declaration out with `combat.removeFromCombat(c)` (`V2Asks.java:970-972`). `removeFromCombat` removes the card from its band, but the band stays under its defender in `attackedByBands` (`Combat.java:646-655`). The next `addAttacker` of the card makes a new band (`Combat.java:292-295`).

- **What the residue reaches.** `GameView.updateCombat` puts the empty bands into the `CombatView` (`GameView.java:221-230`). The order of the bands under a defender also differs from a declaration that was right the first time.
- **Why it is probably harmless.** The engine's own Propaganda path leaves empty bands the same way (`PhaseHandler.java:670`), and the readers I checked skip empty bands (`isPlayerAttacked`, `orderBlockersForDamageAssignment`, `fireTriggersForUnblockedAttackers`). `V2Snap` reads attackers, not bands.
- **The gap.** It is a residue of a refused declaration that no proof can see, because both arms carry it alike.

The block's refusal (`undoBlockingAssignment`) leaves nothing that I could find. `addBlocker` does not set the band blocked; that is done after the declaration. I did not check the random stream across a refused declaration.

##### A2. The proof never injects inside an ask the model answers, and it now refuses a swallowed injection without reporting it

**Where injections land.** `pr.inject` is called only in `V2Controller.stock` (`V2Controller.java:206`). Since stage 3, an injection never lands inside a callback the seat answers itself, such as `chooseModeForAbility`, `chooseNumberForKeywordCost` or `chooseNumber`. The place table lists none of these. From the proof's frames, 5,093 undone actions held an ask the model answered, so the undo after such asks is exercised:

- `chooseModeForAbility` 2,873;
- `chooseNumberForKeywordCost` 2,220.

But no refusal ever arrives between an ask's write and its answer, or between two asks of one action. A `Refused` thrown inside `V2Asks.put`, for example from a fault's stock call at depth 0, is the case that is not exercised. My script is `inside.py`.

**What `8f0a01573a` changed.** It refuses at the end any action that stood after its injection landed, and counts it as `stood after <place>`. That is right for a cancel the engine takes as an answer. For a throw, though, it is the engine swallowing a `Refused`, and in play the controller's own refusals (`optional_costs_changed` and the like) would be swallowed the same way and leave a half-made action. The proof now turns that signal into a silent refusal. The report prints only the top 30 places, so a `stood after throw` count would not show.

- **In this proof the count is 0.** No `stood after` line is in any worker's log, and `chooseModeForAbility` can no longer be injected, because the seat answers it.
- **What I would add.** The report should print `stood after` apart, and a `stood after throw` should miss the bar.

##### A3. The number cut writes an answer the heuristic did not give

`V2Asks.number` cuts `hi` to `lo + 99` before `put`, for a recorded seat too (`V2Asks.java:257-268`). A recorded heuristic answer above the cut is counted `number_outside:` and written clamped, while the engine applies the heuristic's own value. The frame's pick is then not the answer that was played. For the model's seat, the cut makes the ask narrower than the legal set, for example a choice of a number up to a life total above 99. That is counted `number_cut:`, and the doc says so.

In the proof the cut was hit only at `chooseNumberForKeywordCost`, 2,232 times. There the random answerer takes a multikicker-style count up to 99, which then fails to pay. `number_outside` is 0.

The catalogue's row for `assignCombatDamage` says the range is "what remains after the minimum owed to the rest". The recorder writes `0..left` (`V2Asks.java:1085`).

##### A4. `HashTables.hold`: sound, with three nits

The restore holds the table at its size and puts back the limit the first put made, which equals the captured map's limit for a HashMap at 0.75 load. A map with a custom load factor would come back with the default limit. I found none in the game state. Three nits:

1. `release` is not in a `finally`. A `put` that throws leaves the threshold at `Integer.MAX_VALUE`, and the map never grows again. The undo then reports the problem, so the game voids.
2. The comment `/** Gives an emptied container a table of the given length again; ... */` now sits above `hold` and not above `resize` (`GameMemento.java:584-585`).
3. A treeified bin (eight or more colliding keys in a table of 64 or more) does not iterate in insertion order after a re-put. `sameMap` would report it, and the game would void instead of drifting.

`LinkedHashMap` is rightly left out (`GameMemento.java:530`), and `ConcurrentHashMap` and `IdentityHashMap` have no limit to test first.

##### A5. `Card.cp2card`: sound within a game

A mark copies the key set and an undo keeps only those keys. Nothing that outlives the undo holds a dropped display card that I could find:

- the view and the tracker are restored, and the AI cache is restored;
- the map is read by `get`/`put` only, so the table size it keeps after `retainAll` does not change an order.

The map is static and is never cleared between the games one JVM plays. That is older than these commits, and the same in both arms.

##### A6. My own side effect

My first build used `mvn ... install` and not `package`. It wrote the pin's module artifacts into `~/.m2`. A build that resolves the fork's modules from `~/.m2` without `-am` now gets the pin's committed modules. A build with `-am`, which is what the project's scripts use, is not affected. The user may want to know before a single-module build in `../forge-b1`.

#### Tried to break, could not

- **`V2Base.stock`.** The controller is put back in a `finally` only when `stockDepth` returns to 0. So a nested call, a throw or a `Refused` passing through leaves the seat's controller in place. Injection fires only at depth 0, and `opening` and `last` are set before the install.
  - **A callback reached while the inner controller is installed** goes to `PlayerControllerAi` and is answered by the heuristic. That is the hole of D1.
  - **`dangerouslySetController`** also flips `PlayerView.isAI` around each call. Nothing of v2 reads that field, and the undo restores views.
- **The counter classes against `callbacks.yaml`.** My script, `classes.py`, compared them by name and by signature.
  - No method name has rows of two dispositions.
  - `UNENUMERATED` is exactly the catalogue's `unenumerated` rows, and `NO_DECISION` holds only `shown`, `lifecycle` and `outside` rows.
  - The catalogue's lifecycle getters (`getPlayer`, `getGame`, `isAI` and the like) never pass through `stock`.
  - The `procedure` rows and `chooseOptionalCosts`, which is `removed`, are counted `stock:`, as the doc says.
  - The one mismatch is not in the code but in the catalogue's row for `orderCosts` (D3).
- **Forced asks.** `V2Ask.answers()` and `V2Answerer.only()` agree for every form and range I worked through: set with min = max = n, min = 0 with max = 0, a repeating set with one option, an order with one item, a number with lo = hi. A forced ask does not draw from the answerer.
- **The frame checker's two folds.** In the proof's frames, `swap_left_out_unseen_commander` dropped 2 of 480 seat-swaps, and `swap_twins_folded` folded 1 answer. The twin fold moves only the seat's own picks among options identical to it, and the asks themselves are compared unfolded. It cannot hide an option whose content or order moves with hidden information.
- **`V2Asks.obs`.** It discloses to the asked seat only the options in a library or a hand, and the cards of a `DelayedReveal`. I found no callback where the rules hide those cards from the seat that chooses among them, but I did not search the pool for an effect whose chooser is not the viewer.
- **`V2Stops`.** Each seat's share stream has its own seed (`AnvilRun.java:1150-1152`). It is drawn only at a fresh ask at a stopped step, never at a re-ask after an undo, so an undone action does not move it. A skipped ask changes the game only as a pass does.

#### Not done

- **Code I did not read.** `647ef742d2` (the tracker and phasing), `V2Costs`, the `V2Recorder` rewrite, and `4217a32bab` beyond what A2 needed.
- **The random stream across a refused attack or block.** I did not check it.
- **An effect whose chooser cannot see the options.** I did not search the card pool for one (point 4).
- **The cause of the 49 heuristic-seat `chooseSpellAbilitiesForEffect` asks.** I did not confirm it: I read them as the seat's own landfall triggers, so the recorder's choices inside `playSpellAbilityNoStack` are written for a heuristic seat but not for the model's.
- **A proof run.** I played no proof arm. I played 24 plain games with `-v2seat random` and no model server, at most 4 JVMs at once:
  - 4 in `csa1/`;
  - 20 in `csa2/`, with the model's seat on the Provisioner deck `dc-863788`, games 220-224, 410-414, 610-614 and 815-819 of the proof's pairs file.

All my processes have ended. The worktree `../forge-s3-review` is left in place for the user to prune. Its one change is the untracked `forge-gui-desktop/src/test/java/forge/ai/anvil/V2ReviewTest.java`, and it has build output under `target/`.
