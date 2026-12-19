# An Opus instance's review of the proof of v2's undo point (2026-12-18)

Reviewed: the fork branch `v2-build1` at `5a27ed26e5` (three commits on the pin `edeae5948a`): `forge.ai.anvil.V2Controller` and its undo of a refused action, the proof's two arms in `ForkUndoMeasure.V2Proof`, and `scripts/b1_ctl_proof.sh` and `scripts/b1_ctl_proof_report.py`. The controller session launched it 12-18 as a subagent, briefed to break the proof, as the standing rule for restore proofs has it. It ran about 47 minutes beside the proof runs, made a worktree of its own (`../forge-ctl-review`, detached at `5a27ed26e5`, unedited and unbuilt by it), and played one run of six games (`data/runs/ctl-review-views-20261218-123741`). It committed and pushed nothing. The review below is as it was given; the references are its own.

**Verdict as given:** the claim was not broken. No residue of an undone action was found, in the game's state or in either arm's digest. The instrument has three gaps: it counted nothing of the view layer, which v2's observation reads; its oracle arm can only find a residue that changes the digest within a game; and its refusals rarely fall after a cost with side effects is paid. Two smaller faults are named, one of the controller and one of its counters.

**The session's reading:** every point holds as written, and one of them was a residue the proof then found live. The view layer is counted since; a third of the marked actions are now refused once they have stood, with every cost paid and the action on the stack; a hand-built case sacrifices a creature with a dies trigger as a cost and refuses the action after it stood; both arms now write frames and each game's id counters and static counters are compared between them; and the mark-failed road and a wrapped refusal's reason are fixed (`4217a32bab`). The report misses the bar on a line it cannot parse and on a seed that differs between the arms. One thing the comparison of the arms' counters found is the session's own: the two arms ended every game on other id counters, because the inject arm wrote frames and the oracle arm did not, and a listing draws ability ids. The review named `Card.cp2card`, the static map of cards built for display, among what the oracle could not see (A2). The session registered it and did not fix it, and the 240-game proof of `5a27ed26e5` then failed on it: a display card built inside an undone cast of a double-faced commander kept ability ids the undo had rewound, an effect card's name carried the shifted number into the state, and 2 games of 240 folded to other digests and a third voided. The undo drops such entries since `4732d78e38`, and the map's size is among the static counters the arms compare. The review held nothing up; the session's own triage of it cost one failed proof run.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| D1. The proof counted no field of the view layer, and v2's observation reads views | `V2Proof.compare` dropped every name tagged `view:` from its counts | Holds. Fixed: a view field that differs right after an undo is counted as any other. In 24 games with every finding closed (`s2c` development jar) 4,364 whole-state walks after an undo read no difference, views included. |
| A1. Injections rarely land after a cost with side effects is paid | The dry run's places: depth 1 to 3 took 736 of 835, and 3 fell on a sacrifice | Holds. Fixed two ways. Of every three marked actions one is now refused at its end, after the engine took it whole. In those 24 games 278 actions were refused at their end, 46 of them through a sacrifice, 28 through life paid, 14 through a discard and 14 through an exile. `V2ControllerTest.anActionThatStoodWithASacrificePaidIsUndoneWhole` pays a sacrifice with a dies trigger, lets the ability reach the stack, refuses, and compares the state, the statics, the waiting triggers, the stack and the battlefield with the mark's |
| A2. The oracle cannot see a residue that changes neither play nor the digest: ids, statics, `Card.cp2card` | By reading, as the review did | Holds. Each arm now writes the id counters and the static counters a game ended on, and the report compares them by name. In those 24 games the id counters are the same in 24 of 24 and no static counter differs, with 9 names in common at the least. `Card.cp2card` was left out at first and was live (above); the undo drops the entries made since its mark and the map's size is compared since `4732d78e38` |
| A3. When a mark cannot be taken the answerer is not put back and the seat is not asked again as after a refusal | `V2Controller.playChosenSpellAbility`, the `mark_failed` road | Holds. Fixed: the road restores the answerer, closes the option, asks again and tells the proof, and the frame holds the attempt as an undone action. No mark has failed in any run |
| A4. A refusal thrown beneath `GameAction.moveTo` arrives wrapped and is filed as `threw:RuntimeException` | `GameAction.moveTo` wraps any exception in a new one | Holds. Fixed: the cause chain is read, and a wrapped refusal is filed under its own reason |
| A5. The count of plays without a pass includes refused attempts and outlives the undo | `streak++` before the mark, reset by a pass | Holds, and is kept: the engine's own count for an AI seat does the same and both arms count alike. [v2-controller.md](../design/v2-controller.md) says so |
| The report drops a malformed line silently and never compares seeds | `scripts/b1_ctl_proof_report.py` | Holds. Fixed: a line of the proof that does not parse and a seed that differs between the arms each miss the bar |
| The random answerer cannot pass after a refusal until every option is closed | Its counter is put back to where it stood before the ask | Holds, by design: the stand-in is deterministic and a model samples again. The reference doc says so |

## The review as given

### Review of the proof of v2's undo point (forge-b1 at 5a27ed26e5)

#### 1. Verdict

I did not break the claim. I found no residue that survives an undo: none in the game's state and none in either arm's digest. The proof has three gaps. It excludes the view layer from every count, though v2's observation is built from views. Its oracle can only find a residue that changes the digest within a game. Its "late refusal" load is thin: costs with side effects are almost never refused after they are paid. There are also two small instrument and controller faults (D1, A3). I spent about 47 minutes. Each item below says whether it was demonstrated or only argued.

#### 2. Demonstrated

**D1. The proof reads none of the view layer, and v2's observation reads views.** (A demonstrated blind spot, not a demonstrated residue.)

- **Cause:** `ForkUndoMeasure.java:1192` counts only differences whose name does not contain `view:`. `fieldName` (`ForkUndoMeasure.java:355-357`) tags every field of `forge.trackable.*` and every `TrackableObject` subclass as `view:`. View differences are recorded only under `-Danvil.v2.proof.asks=true`, and even then outside every count.
- **The digest does not cover it either:** `ForkFidelityCheck.digest` reads the game, not views.
- **Why it matters:** the model's observation is built from views. `V2Snap.choices` (`forge-ai/src/main/java/forge/ai/anvil/V2Snap.java:271-320`) reads `CardView` chosen colors, types, number, player, cards and named card. A view the undo failed to restore would pass every bar of the proof while the model sees a wrong board.
- **What I ran:** the inject arm with the asks flag on, to make the view differences visible:

```
cd /home/tyrathalis/Everything/Projects/Anvil && S=/home/tyrathalis/.cache/claude-tmp/claude-1000/s/105081727400/scratchpad/ctl-review && FORGE_DIR=/home/tyrathalis/Everything/Projects/forge-b1c ANVIL_ALLOW_JAR_MISMATCH=1 ANVIL_EXTRA_JVM_OPTS="-Danvil.v2.proof=inject -Danvil.v2.proof.dir=$S/r1/refused -Danvil.v2.proof.walk=2 -Danvil.v2.proof.asks=true -Danvil.v2.audit.clock=36000" uv run python -m anvil.bridge.harness launch --pairs-file data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt --games 6 --workers 6 --bridge local-random --bridge-seats 0 --no-tape --purpose ctl-review-views --seed-base 20261216 --jar data/runs/m14-b1/forge-b1-ctl-s2.jar --forge-args "-v2frame beside-results -v2seat random"
```

- **Result:** games 0, 2, 3, 4 and 5 finished with 1,630 marked actions and 1,550 whole-state walks. Right after an undo there were **zero** view differences, so in this corpus the memento does restore views.
- **At the next ask** the only view differences were the loop's rebuild: `TrackableObject.props` EnumMap content, new or gone `TrackableCollection`, `KeywordCollectionView`, and once `CardType`.
- **Meaning:** the claim holds for views in these games, but the bar would not catch it if it failed. Fix: count `view:` names under `after_undo` like any other field (they were 0 here, so the bar would still pass), or digest what `V2Snap` reads at each fresh ask.

#### 3. Argued (not run)

**A1. The injections barely reach refusals after a cost with side effects is paid (point 7 of the brief).** This is from the dry run's own figures (`scratchpad/cp-dry4/report.txt`, 24 games):

- **Where the injections land:** depth 1 to 3 take 736 of 835. Depth 4 to 7 take 99, and depth 8 to 12 none. A planned injection whose depth is past the action's last callback never fires: about 3,830 were planned and 835 landed.
- **Which callbacks:** mostly `getCostDecisionMaker`, `cost:CostPartMana`, `payManaCost` and `chooseTargetsFor`. Only 3 hit `cost:CostSacrifice` and 27 hit `cost:CostTap`. None hit discard, life, exile, delve, convoke or a search as a cost.
- **Natural refusals** are mostly a mana payment the heuristic tried and could not finish: 6,225 "refused after payManaCost". That does exercise partial mana payment plus refund.
- **Not shown:** a refusal after a sacrifice that triggers, a discard, life paid, or a replacement effect inside the action.
- **What would settle it:** a hand-built `AnvilUndoTest`-style case that sacrifices a creature with a dies trigger as a cost, then throws at the next callback. It should check the trigger handler's waiting list, the `Zone.cardsAddedThisTurn` multimaps and the LKI. Alternatively, bias the plan so the injection fires on the last callback of an action, not at a fixed ordinal.

**A2. The oracle proves "undo equals skip", and both arms run the loop's tail and head.** `PhaseHandler.mainLoopStep` (`forge-game/src/main/java/forge/game/phase/PhaseHandler.java:1222-1252`) runs the same work after a false return in both arms: `copyLastState`, `loopCount++`, the SBA check, `GameEventPlayerPriority` and `stashGameState`. So the oracle cannot see anything that the loop writes from leftover state. This is narrowed but not closed by `reask_digest_diff`, which was 0 in every game I read, and by the `after_undo` walk, which was clean.

- **A residue the oracle cannot see:** one that changes neither play nor the digest within the game, such as SpellAbility, stack or view ids, the game log's text, Sentry breadcrumbs, or `Card.cp2card` (a static map that a first `getCardForUi` inside an undone action would fill; `Card.java:7610`; the SpellAbility ids it consumed are rewound while the cached card keeps them).
- **What would settle it:** run the two arms in one JVM order and compare `AnvilUndo.staticsText()` and `PerGame.idCounters()` at the end of each game.

**A3. The controller's `mark_failed` road is not the undo's road.** `V2Controller.java:314-319`: when `AnvilUndo.mark` returns null, the option is closed but `again` is not set and `answerer.restore(asked)` is not called. So the next ask lists again and draws a fresh answer.

- In play, a failed mark therefore moves the answer stream, which an undo does not.
- In the proof, the oracle (which knows nothing of mark failures) would play that option bare, and the arms would part. The failure would be caught, but filed as a difference with no cause given.
- **Fix:** handle it like the SKIP road: restore the answerer and set `again`.

**A4. The reasons a throw is filed under can be wrong.** `GameAction.moveTo` (`forge-game/src/main/java/forge/game/GameAction.java:789-799`) catches any exception, adds a Sentry breadcrumb and throws a new `RuntimeException`. A `Refused` thrown from a callback under `moveToStack` (for example a replacement choice) therefore reaches `playChosenSpellAbility` as `threw:RuntimeException`, is counted as `action_threw:RuntimeException` and prints a stack trace. It is still undone and still marked `injected`. The proof's `why` table is unaffected, but the fault counters in play would count these. Not run.

**A5. The streak counts refused attempts and outlives the undo.** `V2Controller.java:292`: `streak++` comes before the mark and is reset only by a pass, not by a commit. Refused attempts count toward the 999 cap that ends a game as a loop draw. This mirrors the engine's own `loopCount` for AI seats and is the same in both arms, but it is a trace of refused actions that can end a game. It is worth one sentence in `v2-controller.md`.

#### 4. Checked and found sound

- **Nothing beneath the callback is on the stack at the undo.** The undo runs in `playChosenSpellAbility` after `PlaySpellAbility.playSpellAbility` has returned or unwound, and `stockDepth` is reset in a `finally` (`V2Controller.java:353-359`).
- **Injection never lands inside a heuristic frame.** It happens only at `stockDepth == 0`. The thread locals `ComputerUtilCost.ASKING`, `ComputerUtil.CHECKING_THREATENED_SACRIFICE` and `AITimeoutTracker` are cleared in a `finally`. `SOURCE_MEMO` is armed only by the old scan.
- **The heuristic's eval thread** (`AiController.java:3659`) belongs to the heuristic's own priority, which the v2 seat never takes.
- **`mainLoopStep`'s locals:** `originZone`, `triggerList` and `saHost` are read again after the undo against restored cards, so no zone-change trigger fires. `incAnvilPriorityGrants` runs once per step, outside the loop. The undo manager's barrier comes before the mark.
- **Random streams:** no `nextGaussian` (whose cached value lives on the outer `CountingRandom` and is not copied by `restoreInPlace`), no `ThreadLocalRandom` outside token art (pinned), and no game-held `java.util.Random` fields.
- **The answerer:** `V2Answerer.Random` keeps one counter, saved at the ask and put back in both the undo road and the SKIP road. A consequence: after a refusal the seat cannot pass until every option is closed, because the first draw repeats.
- **The listing's reuse** is gated on a stamp made only of restored quantities (draw count, log size, stack, turn, phase).
- **Sweep of static collections** in forge-ai, forge-game and forge-core: nothing new beyond the brief's list, except the pure interning maps `CounterKeywordType.sMap` and `CounterCustomType.sMap`.
- **Opaque fields:** the latest forkcheck `undo-opaque.txt` (`data/forkcheck/run-b1-undo-undo3-main5/`) lists no mutable opaque object a cast writes in place. `ManaCost`, `PaperCard` and `FSnapshotTable` snapshots are immutable or caches, and `SpellAbility.manaCostBeingPaid` is set only in `PlayEffect`.
- **Reproducibility:** game 0's folded digest in my run, `3a4895ed0a2c7fc1`, equals the dry run's game 0. That holds across the dev jar and the commit's jar, walk 5 against walk 2, and the asks flag off and on. The instrument's settings do not move play.
- **The report** (`scripts/b1_ctl_proof_report.py`) misses the bar on a missing game, a short arm or harness record, a count mismatch, unclean undos and after-undo differences.
  - It drops a malformed `why`, `at` or `field` line silently.
  - It never compares seeds between the arms, though a seed difference would show up as a digest difference anyway.
  - `diff_at_ask` and `other_diff` are outside the bar by design; in the dry run the only "other" difference at the ask was `CombatView.nextId`.

#### 5. What I created

- **The worktree** `/home/tyrathalis/Everything/Projects/forge-ctl-review`, detached at `5a27ed26e591312faa1e5181a3c35ddb961ac0f2`. It is unedited and unbuilt, and left in place. My run used the clean `forge-b1c` and the commit's jar instead.
- **One run,** `data/runs/ctl-review-views-20261218-123741` in the Anvil repo: inject arm only, 6 games, 6 workers, with the `refused/` lists under `/home/tyrathalis/.cache/claude-tmp/claude-1000/s/105081727400/scratchpad/ctl-review/r1/`.
  - It was still playing game 1 when I handed back. It will end on its own; its PIDs are harness 1245472 and 1245557, and JVM 1245744.
  - All five finished games are `won`, with `unclean 0`, `diff_after_undo 0` and `reask_digest_diff 0`.
- Nothing was committed, pushed or deleted, and no process I did not start was touched.
