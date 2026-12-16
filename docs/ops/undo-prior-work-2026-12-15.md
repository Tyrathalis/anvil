# Prior work on undo in Forge, and what `O-095` should build on (2026-12-15)

**Forge already has a whole-game save and restore, it is in the pin, and `O-095` should build on it and not write its own.** The contracts' sentence that Forge gives no whole undo ([v2-contracts.md](../design/v2-contracts.md), 2.2.10) was too strong. What Forge lacks is the random stream, the controllers' state and a proof. The user asked 12-15 for this reading before any undo is built, and whether saving and reloading state is simpler than undoing. **The user agreed 12-15 that `O-095` builds on the memento.**

Read by the session in the fork at `a56adb3c27` and against upstream `d39bff03e9`: `UndoManager.java` whole, `GameMemento.java` lines 1 to 140, 199 to 400 and 456 to 500, `PlayerControllerAi.playWithRollback`, and the thirteen upstream pull requests named below. Nothing was run, so no cost or fidelity figure here is the project's own.

## What exists, oldest first

| Work | State upstream | What it is |
|---|---|---|
| Undo of a mana ability | Long standing | `SpellAbility.isUndoable` and `ManaRefundService` reverse one mana ability at a time. This is the undo that covers only some mana generation. |
| `GameSnapshot`, the "experimental restore" ([#4794](https://github.com/Card-Forge/forge/pull/4794), 2024) | Abandoned | It copies the game and copies state back into the live cards. Its preference is commented out. It leaves out counters and damage ([#12607](https://github.com/Card-Forge/forge/pull/12607)), and the maintainers say they no longer use it. |
| Multi-step undo on that snapshot ([#10294](https://github.com/Card-Forge/forge/pull/10294)) | Closed 08-01 | Its author closed it as large and brittle. |
| `GameCheckpoint` ([#12147](https://github.com/Card-Forge/forge/pull/12147)) | Closed 10-13 | A reflective save in place, in 53 files. Its author measured 20 to 25 ms for a capture and for a restore with 321 cards in the game. It was closed in favour of the next row. |
| `UndoManager` and `GameMemento` ([#12226](https://github.com/Card-Forge/forge/pull/12226), [#12603](https://github.com/Card-Forge/forge/pull/12603), [#12753](https://github.com/Card-Forge/forge/pull/12753)) | Merged 10-11 to 11-09, maintained | The human Undo button. It is in the pin, and upstream has not changed the package since. |
| A cancelled human cast restores its prompt's checkpoint ([#13156](https://github.com/Card-Forge/forge/pull/13156)) | Open, in review 12-11 | It restores the memento when `playChosenSpellAbility` fails, which is the cast path v2's seat takes (`O-096`). [#13320](https://github.com/Card-Forge/forge/pull/13320), [#13171](https://github.com/Card-Forge/forge/pull/13171) and [#12284](https://github.com/Card-Forge/forge/pull/12284) are open beside it. |

No fork with undo work beyond these pull requests was found. GitHub's code search does not index forks, so a fork that never opened a pull request would not show.

## What the memento does

- **It is a save and reload of state, in place.** `GameMemento.capture` walks every object reachable from the game by reflection and stores each field that is not final and the contents of each collection, map and array. `restore` writes them back into the same objects. No object is replaced, so every reference the harness and the controllers hold stays valid.
- **It has an entry made for our case.** `UndoManager.markForRollback` takes a self-contained snapshot before one action, and `rollbackTo` puts the game back and reports whether the restore was clean. Upstream's own AI cast uses it (`playWithRollback`) behind a constant that is off since [#12529](https://github.com/Card-Forge/forge/pull/12529), which says phones ran out of memory.
- **The fork has used it once.** `CopierStateTest` marks, casts and rolls back in a copied game and compares the state.

## What it does not restore

1. **The random stream.** `MyRandom` is outside the walk, and the human undo treats a random draw as a barrier. The fork already saves and restores the stream by serialising it (`AnvilRun.snapshotRng`).
2. **Anything outside `forge.game`, `forge.trackable` and `CardType`.** That is the heuristic's memory, the controllers and the bridge's own state. Player controllers, the event bus, the match, the rules and the log are skipped by name.
3. **Static fields.** The id counters of abilities, triggers and static abilities are not rewound.
4. **Closures and view collections.** An anonymous class is kept by reference and its captured state is not saved.
5. **What a seat was shown.** A restore cannot take back a reveal, which is the contracts' rule 3.2.6 and not the memento's job.

A mark can also be refused when the heap is short, and a restore can report problems. Under 2.2.10 either is a void game.

## Save and reload against undo

| Mechanism | Exact? | Cost | Verdict |
|---|---|---|---|
| The memento, in place | To be proved; the gaps above are named and small | A walk of the whole game at each mark, not measured here | **Recommended.** It is the save and reload the user asked about. |
| A copied game, swapped in on a refusal | No. The copier diverged in 60 of 500 forkcheck games ([ADR-0128](../decisions/ADR-0128-m13-upstream-merge-20261118.md)), and the harness holds the original's objects | A copy at each action | Not taken. |
| Replay from the seed to the action | Yes, by the determinism the project already proves | The whole game so far at each refusal | Kept as the proof's oracle, not as the mechanism. |
| Deciding every cost part before paying any | Yes | A rewrite of the engine's cast procedure, against 2.7.1 | Not taken. |
| A reverse operation for each cost | Only what is written | Every cost type, for ever | Not taken; upstream gave this up. |
| The dev mode's saved game state | No, it is a text puzzle format | None | Not a candidate. |

## What `O-095` becomes

1. **Measure first, on the merged pin.** A harness flag takes a mark and restores it at every priority ask of the standing 500 seeds, with the random stream saved beside it. Identical trace hashes show that a restore changes nothing, and the wall time against the plain run is the cost.
2. **Then undo real actions.** A recorded action is played, rolled back and played again, and the game must match the game that played it once. A difference names a gap to fix.
3. **Add the three things the memento leaves out:** the random stream, the bridge's own state by an action mark, and a count of every refused mark and unclean restore as a void.
4. **Send fixes upstream.** A gap found by the proof is a small tested change to a maintained class, which is what the upstream stream is for.
