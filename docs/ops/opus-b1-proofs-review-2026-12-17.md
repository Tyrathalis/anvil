# An Opus instance's review of Build 1's first proofs (2026-12-17)

Reviewed: the fork branch `v2-build1` (four commits on `08a27b571b`, tip `33320f3940`), `scripts/served_proof.py`, `scripts/b1_prove.sh`, and the jar's identity in `anvil/bridge/harness/jarid.py` and the harness. The fork session launched it 12-17 as a subagent, with the user's standing word of 12-16 that an Opus instance may review while Astra and Neon are out. It ran 15 minutes, started no JVM, and wrote only in `data/runs/opus-2026-12-17-b1-proofs/`, where its 10 programs and their output are. It was told to break the served proof, the jar's identity, the reading of the forkcheck's directory dependence, and the copy fix.

**Verdict as given:** the reading of the null's one differing game is right and the jar check works for today's jars, but the copy fix changes lookahead and Monte Carlo games, which neither proof plays; unnamed jars still ran unrefused; and the user's Forge preferences reach play unrecorded.

**The session's reading:** the first three findings hold. The second is fixed the same afternoon. The first is not a fault of the fix: it is what the fix is for, and the record now says the pin `33320f3940` is proved to play as `08a27b571b` only without lookahead and without the Monte Carlo opponent. No figure on `08a27b571b` exists for either. The third is `O-123`. The review did not hold the pin's move up.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| 1. The copy fix is not shown identical where copies play | `served_proof.py` passes neither `-search` nor `-mc`, by reading; `AnvilRun.java:2096` makes a `GameCopier` copy | Holds. The scope of the proof is stated in the state of record, the lineage and `O-113`'s close. No arm was added: a searched or Monte Carlo arm would show games that differ, which is what the fix does |
| 2. An unnamed jar, or a `.commit` file that is not a hash, runs unrefused as the checkout's commit | `jarid` on `data/runs/b1-sort/forge-b1-sort-scratch.jar` printed "unnamed" and exit 0 | Holds. Fixed: an unnamed jar and an unreadable `.commit` file are refused like a jar of another commit, and the two are told apart (`tests/test_jarid.py`) |
| 3. Three user preferences reach play: `FILTERED_HANDS`, `MULLIGAN_RULE`, `PERFORMANCE_MODE` | The file holds false, London and false; `MulliganService.java:42` reads the rule. The other two sites were not read | Open (`O-123`) |
| 4. The heuristic's five-second timeout and its must-attack thread pool | `Game.java:102` holds `AI_TIMEOUT = 5`; whether it fired was not checked | Open (`O-124`) |
| 5. Hash order by class identity sets a floor of about one game in 200 | `StaticAbility.java:76` hashes `StaticAbility.class` with the id; `Card.java:177` is the map. All four candidates then differed from the null in game 30 alone: the order of those options, and which Explorer the heuristic's land play names | Holds. `served_proof.py compare --null` now sets such a game aside and names it. Open (`O-125`) |
| 6. The null ran from `../forge` and the candidates from `../forge-b1` | The four candidates match the null in 199 games of 200 across that difference | Closed by the result |
| 7. Coverage of the 200 games | Not recounted | Taken as given; the gaps are `O-127` |
| 8. Other holes in the jar's identity | `tape_replay.py`'s `DROP` read: it lacked `forkcommit` | The replay is fixed. The drivers that start Java themselves and a dirty checkout that is recorded and not refused are `O-128`. `meta.txt` holds both commits |
| 9. What a copy still shares with its original | Not checked | Open (`O-126`), with the undo |

## The review as given

**Verdict.** The reading of the null's one differing game is right, and the jar-identity check works for the jars built today. But the copy fix changes exactly the paths that neither proof plays: lookahead and the Monte Carlo opponent, which the recipe of record uses. So a "same" result does not show that the copy fix leaves the recipe's games unchanged. Separately, unnamed jars, including a scratch jar of uncommitted code, still run unrefused and are recorded under the checkout's commit. And the user's Forge preferences file still feeds play in `AnvilRun` without being recorded.

Programs and their printed output are in this directory. No JVM, server, game or build was started. Neither repository was changed.

## Findings, most serious first

### 1. The copy fix changes lookahead and Monte Carlo games, and neither proof plays either one (read, plus counts)

- **What the fix touches.** `f3f123279f` changes what a `GameCopier` copy does to its mainline. The 12-16 measurement found that a copy which plays through an untap step changed the mainline in 11 of 500 games (`docs/ops/undo-measurement-2026-12-16.md`, section 5).
- **Who plays such copies.**
  - Lookahead: `AnvilRun.java:2096` (`new GameCopier(game).makeCopy()`).
  - Flat Monte Carlo: `FlatMonteCarloPicker.java:1930` (`GameSimulator.forRollout`).
  - The recipe of record uses both. `docs/generated/recipe-of-record.md` lines 77-84 list `-search`, and line 93 lists `--mc-frac 0.1` and `--arms-lookahead on`.
- **What the served proof plays.**
  - `served_proof.py run` passes no `-search` and no `-mc` (lines 201-206).
  - The null shows `"copy_priority": {}` in `data/runs/sp-null-a-arms-report.json`, so no lookahead copy was made.
  - `Game.AI_FLAT_MONTE_CARLO` defaults to false (`Game.java:106`), and `AnvilRun` switches it on only under `-mc` (`AnvilRun.java:1142`). So no Monte Carlo rollout ran either.
- **What the forkcheck shows.** Its heuristic seats run no Monte Carlo. Its own fork copy held shared lists in only 2 of 499 seeds, and both were empty (same doc, section 5). Its fork-fidelity counts for the copylists jar match the baseline (461/36/2/1, `data/forkcheck/run-b1-copylists/compare.txt`), but that is all they can show.
- **Consequence.** A pass on both proofs certifies `f3f123279f` only on the unsearched, non-Monte-Carlo path. Searched reads and the 10% of training games with a Monte Carlo seat are not covered. By the 12-16 measurement, the fix is not behavior-identical where copies play.
- **What to do.** Either treat this commit as a boundary for `-search` and `-mc` games, or add the two arms described in finding 7 before calling it identical.

### 2. An unnamed jar or a malformed `.commit` file runs unrefused, recorded under the checkout's commit (ran)

- **The scratch jar.** `data/runs/b1-sort/forge-b1-sort-scratch.jar` has a `.commit` file that reads `08a27b571b+sort(uncommitted)`.
  - That text fails `_HASH.fullmatch` (`jarid.py:23,54`), so the jar is classed `unnamed`.
  - `problem()` returns None for an unnamed jar (`jarid.py:70-71`).
  - `provenance()` then records `fork_commit` = the checkout's head, `08a27b571b…`, with `jar_mismatch: None` (`scratch_jar_provenance.out`).
  - So a build of uncommitted code is written into the manifest as the pin.
  - The warning it prints is also wrong. It says the jar "has no .commit file beside it", and it has one.
- **How common unnamed jars are.** `jar_names.py` classes every Forge jar of 20 MB or more under `data/` and in both `target/` directories: 4 are named by their manifest, 63 by a `.commit` file and 31 are unnamed (`jar_names.out`).
  - Both jars in the research checkout's `target/` are unnamed: `2.0.15-SNAPSHOT` and `2.0.17-SNAPSHOT`.
  - `_find_jar` takes the newer of the two by mtime when no `--jar` is given (`orchestrator.py:192-200`). So a default run on the research checkout gets no check at all, which is O-101's original case.
  - `run_forkcheck.sh` passes unnamed jars too: `jarid main()` exits 0 when `problem()` is None.
- **`.commit` files are trusted as clean.** A file that holds a bare hash gives `dirty: False` (`jarid.py:57`). Three such files sit beside diagnostic builds: `merge-20261215-diag`, `undo-measure-diag` and `undo-measure-leak`. Nothing says whether those were built from a clean tree.
- **Suggested change.** Refuse an unnamed jar, or a `.commit` file that does not parse, unless the mismatch flag is set. Record `fork_commit: null`, not the head, when the jar names no commit.

### 3. The user's Forge preferences reach play, are not recorded and are shared with the playable build (read; reaches play by code)

- **The file.** `FModel.initialize` reads `~/.forge/preferences/forge.preferences` in every `AnvilRun` and `ForkFidelityCheck` worker. The harness sets no `-Duser.home` (`jvm_opts` in `run.json`).
- **Preferences that change play:**
  - `FILTERED_HANDS` (`FModel.java:426`) changes how both seats draw their opening hands (`GameAction.java:2433`).
  - `MULLIGAN_RULE` (`FModel.java:428`) picks the mulligan rule (`MulliganService.java:42`).
  - `PERFORMANCE_MODE` (`FModel.java:433`) changes replacement handling (`ReplacementHandler.java:140`).
- **Today's values.** They are `false`, `London` and `false`. The file was last written 12-06. No run manifest records them.
- **Why it matters.** The playable build's GUI writes the same file. A preferences change made while playing Forge would silently change research games.
- **Smaller ones.** `UI_PREFERRED_ART` picks a deck line's printing. A gitignored `forge-gui/forge.profile.properties` in the working directory can redirect the user and cache directories (`ForgeProfileProperties.java:61`). Neither is present now.
- **What I ruled out.** I read `MATCH_AI_FLAT_MONTE_CARLO`'s `keptForFlatMc`, and it does not reach play: it is used only by the deck builders (`CardAiHints.java:50,55`; callers are in `limited/*`).
- **The fix's scope.** The forkcheck fix (`UI_CURRENT_AI_PROFILE`) closes one preference. `AnvilRun` already names its seats' profiles (`AnvilRun.java:928-946, 1110, 1125`), so that preference never reached it.

### 4. The heuristic AI depends on the wall clock and on thread timing (read; not shown to fire in these runs)

- **The deadline.** `Game.AI_TIMEOUT = 5` (`Game.java:102`; `AnvilRun` does not set it). Attack, block and main-phase thinking are cut off when that deadline passes:
  - `AiAttackController.java:1274`
  - `AiController.java:2958`
  - `AITimeoutTracker.check()` at about 20 sites in `AiAttackController` and `AiBlockController`
- **When it would fire.** On a loaded box (`-XX:ActiveProcessorCount=2`, `nice 19`, and timed proofs running beside it), a slow decision takes the cut-off answer.
- **Parallel attack tasks.** Must-attack checks run in a fixed thread pool, and each task calls `combat.addAttacker` in whatever order the threads finish (`AiAttackController.java:1356-1440`).
- **Shared random stream.** The pool's threads inherit the game's random stream as the same object (`MyRandom.java`, `InheritableThreadLocal` with the default `childValue`). Any draw made inside a task would come in thread order.
- **What I did not check.** I did not look for evidence that a timeout fired in the null.
- **Search clock.** `-searchclock` (default 900 s) bounds searched games by wall time.
- **What is fine.** The 20 s bridge deadline poisons and discards a game rather than answering for it (`GrpcBridge.java:164-172`).

### 5. Ordering by identity hash is wider than one map, and it sets a floor most proofs will hit (read; the reading of game 30 is right)

- **Game 30, confirmed.**
  - `Card.mayPlay` is a `HashMap<StaticAbility, CardPlayOption>` (`Card.java:177`).
  - `StaticAbility.hashCode()` is `Objects.hash(StaticAbility.class, getId())` (`StaticAbility.java:76-78`). A `Class` object's hash is its identity hash, which changes with every JVM launch.
  - `GameActionUtil.getMayPlaySpellOptions` iterates that map (`GameActionUtil.java:349`), which gives the land-play options in hash order.
- **The differences in game 30.** `game30_diff.out` holds all 36 differing records: 9 asks whose options are the same as sets, 9 return values and 18 `playChosenSpellAbility` arguments, all on these options. The game's result and its record count are the same.
- **The same pattern elsewhere.** `Trigger.hashCode` (`Trigger.java:486`) and the `CLASS_HASH` constants of `SpellAbility` (`SpellAbility.java:235`) and `ReplacementEffect` (`ReplacementEffect.java:306`) mix in a class's identity hash the same way. Any hash set or map keyed on them iterates in an order that is new each launch.
- **Where it could change play.** Here the choice of source was harmless. Where two sources carry a per-source limit (a `MayPlayLimit` static), which one gets used up would change the game.
- **The floor.** The null's rate is about 1 game in 200. A jar with no change at all would read 200 of 200 only about e^-1 ≈ 37% of the time. So most candidate proofs will print `DIFFERS` in `b1_prove.sh` and need a person to read them, and a real change that first shows as option order looks the same.
- **Options to remove the floor.**
  - Pin identity hashes in the served proof's JVMs, as `run_forkcheck.sh`'s `FIXED_HASH=1` does with `-XX:hashCode=3`. Whether that holds with gRPC threads is untested.
  - Or sort `mayPlay(Player)`'s result by static id in the fork.

### 6. The null does not hold the directory the way the candidates vary it (read)

- **The mismatch.** The null ran the pin's jar twice from `../forge` (`FORGE_DIR` default, `run.json`). The candidates ran from `../forge-b1`, with the mismatch allowed (`prove-*/queue.log`).
- **Why it matters.** The forkcheck has already shown a directory dependence once. I found no duplicate keys in the folders that are loaded by listing: 34,482 card scripts, 688 editions, 864 token scripts and 6 AI profiles (`card_name_dups.out`, `listing_dups.out`). But a directory effect that remains would be charged to the jar.
- **Suggested null.** The pin's jar from `../forge` against the pin's jar from a worktree at the pin.

### 7. Coverage: what 200 served games exercise (ran)

`census_by_seat.out`, `bridge_fields.out` and `rare_paths.out` count the null-a runs. The null-b counts are identical.

- **The served seat answers 20 callback kinds through the bridge.** The most common is the cast or pass ask, with 52,812 bridged asks in 200 games.
- **Bridged paths that are rare:**

  | Path | Games of 200 |
  |---|---:|
  | `chooseTarget` | 1 |
  | `playTrigger` | 1 |
  | Attackers dropped from the answer | 1 |
  | Re-ask a second time | 3 |
  | `chooseSingleSpellForEffect` | 5 |
  | `chooseBinary` | 7 |
  | Divided cast | 10 |
  | Unpayable veto | 10 |
  | Blockers dropped | 10 |

- **Bridged paths never seen:** forced attackers or blockers, attack or block fallback, `oor=True`, and a declined `confirmTrigger`.
- **Never bridged at all, and played by the heuristic for both seats:** every payment and cost ask (`payManaCost` 33,087 asks; optional costs 10,501; convoke 5,321; delve 2,682; X), colors, sacrifice, discard, scry and surveil, replacement choice, pile, card name and others.
- **Missing entirely:** lookahead copies (`copy_priority {}`), the Monte Carlo opponent, held-out precons (another pool and ability table), several workers per server, a resume mid-run, and `games_per_pair > 1`.
- **Detection chance.** The seeds are fixed, so a path is either reached on these seeds or never. A change that alters only a path met in 1 game of 200 has one game in which to show.
- **What I would add, in order:**
  1. A recipe `-search` arm of about 50 games a seat. It covers finding 1, and lookahead is in the recipe.
  2. A `-mc` heuristic-seat arm of about 50 games, for the same reason.
  3. 100 held-out precon games on `abil-precon-m14-qwen3`. The precon reads are references, and they fell across the last boundary for reasons not attributed (`O-106`).
  4. The directory-crossed null from finding 6.
  5. Pinned hashes, or a sorted `mayPlay`, so that the null reads 200 of 200.

### 8. Other holes in the jar's identity (read unless marked)

- **A dirty checkout is recorded, not refused.** `provenance()` refuses a dirty jar, but a dirty `FORGE_DIR` only sets `fork_dirty: True`. Workers play that checkout's possibly edited card scripts. `_verify_jar` on resume checks the head only, not cleanliness (`orchestrator.py:270-276`).
- **`tape_replay.py --jar` now dies for any named jar of another commit.**
  - The replay keeps the stored worker's `-forkcommit`, since `DROP` lacks `forkcommit` (`tape_replay.py:42`).
  - The new check in `AnvilRun.java:290-299` exits 2 on a commit that is not the jar's.
  - That breaks the documented jar-against-jar replay.
  - Without `--jar`, the replay runs in whatever `FORGE_DIR` is set, with no identity check.
- **Many drivers start a JVM directly and never call `jarid`:**
  - `scripts/choice_plan.py:184`, `schedule_sweep.py:285`, `critic_lookahead_read.py:150`, `sched_mint.py:217`, `sched_paired_read.py:224`, `sched_label_retest.py:108`, `payment_certify.py:331`, `payment_rate_sweep.py:65`, `census/run_dc_census.py:127`, `schedule_smoke.py:52`, `precon_cost.py:34`
  - `scripts/m13_mc.sh:49`, `build0_search_smoke.sh:30`, `build2_act_smoke.sh:35`, `build3_act_smoke.sh:53`, `build3_surface_smoke.sh:35`, `build3_pay_chain.sh:117`, `soak/run_soak.sh:41`, `soak/run_scaling.sh:57`
  - Most take `forge-gui` as the jar's own `target/../..`. That is right only if the checkout has not moved since the jar was built. An unnamed jar passes no `-forkcommit`, so its records carry nothing.
- **The manifest names the checkout, not the bundled classes.**
  - `~/.m2` holds `forge-game`, `forge-ai`, `forge-core` and `forge-gui` `2.0.17-SNAPSHOT` jars installed 12-04, from the playable release build.
  - A `-pl forge-gui-desktop` build without `-am` that resolves would bundle them under the head's `Anvil-Commit`. `b1_build.sh` uses `-am`, and a lone `-pl` offline is known to fail on `${revision}`; that failure is the only guard.
  - `package` without `clean` keeps class files whose sources a checkout deleted. I checked the four jars of today, and none holds a class from a later commit.
- **A gitignored card file wins without notice.** `forge-gui/res/cardsfolder/cardsfolder.zip` is gitignored, so neither dirty check nor `b1_prove.sh`'s `git diff -- forge-gui/res` sees it. If present, `CardStorageReader` reads it ahead of the text files (`CardStorageReader.java:97-101`). It is absent today.
- **`meta.txt` names the wrong commit in a mismatch run.** Its `engine_commit` names the resource checkout: `33320f3940` for the identity and copylists forkchecks, whose code is `6b04b31fa6` and `f3f123279f`. A reader that takes `engine_commit` as the code's commit is wrong for those runs. The `jar_commit` line is right.
- **Small inconsistencies.**
  - `AnvilJar.is()` accepts any prefix, even one character (`AnvilJar.java:45-47`).
  - With an allowed dirty jar, `run.json`'s `fork_commit` lacks `+dirty` while the frames' `game` record has it.
  - `tests/test_jarid.py` has no test for an unnamed jar or a `.commit` file that does not parse.

### 9. What a copy still shares with its original (read; most likely to matter first)

1. **`SpellAbility.pipsToReduce`, `tappedForConvoke` and `rollbackEffects`** (`SpellAbility.java:152,154,180`).
   - Each is a `final` memoized `Supplier`. `copy()` starts from `clone()` (`SpellAbility.java:1265`), cannot reassign a final field, and does not.
   - So every copy, last-known-information and `GameCopier` copies alike, shares the same list objects with its original.
   - Play changes them in place at lines 602, 1631, 1638, 1641, 2662 and 2669. These are convoke payment and the rollback of a cancelled cast.
   - The 12-16 measurement already saw `lazy SpellAbility.pipsToReduce` change in the mainline at 16 copies.
2. **`SpellAbility.replacingObjects`**, which is shared on any last-known-information copy (`SpellAbility.java:1282-1284`). `GameCopier` copies every ability with `lki=true` (`GameCopier.java:648-663`). This one is known from 12-16.
3. **`Trigger.triggerRemembered` and `checkedObjects`** (`Trigger.java:74,82`). `Trigger.copy` clones the trigger and reassigns neither field (`Trigger.java:567-585`). `addRemembered` changes the list in place (`Trigger.java:531-535`).
4. **`StaticAbility.ignoreEffectPlayers`** (`StaticAbility.java:64`, final). `copy()` does not replace it. `addIgnoreEffectPlayers` and `clearIgnoreEffects` change it in place (`StaticAbilityContinuous.java:999,1020`). The ability's `view` is shared too.
5. **Other references the copy shares with its original:**
   - `SpellAbility.splicedCards` (changed in place, line 1679), `loseLifeMap`, `chosenList`, `lastStateBattlefield` and `lastStateGraveyard`.
   - `CardTraitBase.copyHelper` points the copy at the original's `CardState` (`CardTraitBase.java:736`). The 12-16 pass saw `CardTraitBase.cardState` change in every game.
6. **`Card.damageHistory`.** `getLKICopy` hands over the same mutable `CardDamageHistory` (`CardCopyService.java:333`, `setDamageHistory` at `Card.java:6110`). `GameCopier` does not copy it at all, so a copy forgets "attacked or dealt damage this turn". That is an omission, not sharing.
7. **What neither `copyFrom` nor `GameCopier` copies:** `changedCardTypesByText` and `newPTText`. They are layer-3 text changes, referenced only inside `Card.java`.
8. **Sound in `Card.copyFrom`.**
   - Keywords, traits and the by-text tables are deep-copied through `copy()`.
   - Colors, types, names and power/toughness go across by `putAll`. Their values are records, `Pair`s or (I believe) immutable `CardChangedType`s.
   - `addHiddenExtrinsicKeywords` already makes its own list (`Card.java:5346`), so the fix closes this table.
   - One remaining issue: in-place list removal also bypasses `FSnapshotTable`'s snapshots. That matters to the undo, not to copies.

## Checked and found sound

- **The reading of seat 0, game 30** (finding 5). The collection is `Card.mayPlay`, and the cause is the identity hash of `StaticAbility.class`.
- **What the frame holds.** The observation sent to the server is the frame's own `dec` record (`Obs.lastDecForBridge`, `PlayerControllerAnvil.java:754-758`). The labels are derived from that record's options. So the frame comparison sees what the server saw, the server's answer (`ans`) and what the engine took from it (`ret`).
- **What `compare` leaves out.** Only a top-level `ms` and the `game` record's `fork_commit`. It does re-serialize any record holding `"ms":` with sorted keys, which hides key-order differences only. Census lines that fail to parse or lack `g` would be skipped silently, but none do in the null (the start and end rows carry `g`).
- **The bridge deadline** poisons and discards a game. It never answers for the server.
- **Seat profiles in `AnvilRun`.** They are sorted and named, so they are independent of the directory listing.
- **The forkcheck fix** gives the seat a named profile list, and 500 of 500 hashes matched for all four jars.
- **Listings with shared keys.** There are no duplicate card names, edition codes, token-script names or AI-profile names in the pin's `res`.
- **The groovy step.** It runs `git` from the module directory. `git status --porcelain` reports the whole tree, untracked files included (no `status.showUntrackedFiles` setting is in force). The three new jars' manifests agree with their `.commit` files and say `dirty: false`.
- **`b1_prove.sh`'s mismatch rule.** It requires a clean worktree and the same `forge-gui/res` tree.
- **The bridge's view of the AI profile.** The `MATCH_AI_FLAT_MONTE_CARLO` preference reaches only the deck builders. Flat Monte Carlo is off in `AnvilRun` outside `-mc`.

## Not checked

- **The four candidate served runs.** Each had about 50 of its 100 games on seat 0 and none on seat 1 when read, so I left them alone.
- **Whether `-XX:hashCode=3` makes the served null read 200 of 200**, given the gRPC threads.
- **Whether an `AITimeoutTracker` timeout fired in any null game.** There is no log of it to count.
- **Whether heuristic seats build `GameSimulator` copies in ordinary play** (`OnePlaySafetyChecker`, the combo solvers) on these seeds. If they do, the copy fix also reaches the unsearched path, through the heuristic.
- **Player-level and game-level sharing in `GameCopier`** beyond the player setters I read, which copy.
- **`Card.copyFrom`'s `CardChangedType` values**, which I believe are immutable but did not confirm field by field.
