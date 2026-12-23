# Opus review, 2026-12-22: the results of the proof chain `b1-v6-proofs-v6s`

**Doc status:** record · an independent review by an Opus instance (a subagent with command access), run after the chain met its bar and before the pin moves, as the bar of interface version 6 asks. It was briefed to break the claim and not to confirm it. Its report follows unedited below the rule, with the launching session's decisions on top.

## What was decided here

**Nothing it found is a fault of the seat's play or of a frame.** Its finding 1 holds: four sub-clauses of the bar had no test. They have one since 22:59 the same night, all pass, and none needed a change to the code they test ([record](../design/m14-running-record.md), 12-22 22:59).

| Finding | Result |
|---|---|
| 1. Sub-clauses that nothing carried | Seven fork tests exchange a hidden card on each road (`5825f70ebc`), and `tests/test_v2_contract.py` has a test of number asks and one of the encoded input |
| 2. The read-not-barred figures | In the record, 12-22 22:59 |
| 3. The undos that are left | `O-207` |
| 4. A heuristic answer with no server fault | Stated in the record and in [v2-interface.md](../design/v2-interface.md); the header of `callbacks.yaml` is corrected at the fork's next change (`O-208`), since the fork holds that file's hash |
| 5. The smaller things | The missing `par` and the run's JVM options are `O-208`; the rest is stated in the report |

The reviewer's programs are in `data/runs/opus-2026-12-22-v6s-results/`. Its figures were read here and not run again.

---

# Independent review of the results of the proof chain `b1-v6-proofs-v6s`

Reviewed: fork `c0cfeea3ae`, jar `forge-b1-v6s.jar` (sha256 `601b3993…`), Anvil `03dd82c`. No engine run and no worktree of my own were needed. Nothing was changed outside this directory.

## Verdict

**Do not hold the pin for anything play or the frames showed. I could not break the claim on this run's games: every figure I checked in the record's 22:34 entry is right, and my own readers of the raw frames found no answer or closure that breaks the bar and no hidden name or face-down key shown to a seat that had not seen it.**

**The sentence "met its bar in every stage" is still too strong.** The stages passed, but four written sub-clauses of the bar have no stage and no fork test behind them (finding 1), and the read-not-barred figures are mostly not in the record (finding 2). The bar's text says a missed line is fixed before the pin moves. By the letter, then, finding 1 is either closed with small tests or waived by the user by name. My checks on real frames make the risk behind it low, and none of it needs a fork commit or a new chain unless a test fails.

## Findings

### 1. MEDIUM: sub-clauses of the bar that nothing carries (read; partly covered by my own checks)

- **Face-down exchange through a trigger, face-down exile and a reveal.** The bar asks for an exchange of the face on six roads. `V2FaceDownTest` exchanges two cards on the cast road only (`twoMorphsCastFaceDownShowTheSameEvents`). It tests the copy, the hideaway play window and the mixing on a single card, by asserting the text written. No fork test names foretell, manifest or cloak, or the design's named cards Yedora and Jeskai Infiltrator.
- **"The other seat's encoded input does not change."** The fork tests compare event text, not the encoder's input. The encoder's input is compared only by the Python swap, which redraws what the frame *marks* as hidden and so cannot see a face the fork forgot to mark.
  - What I did instead (reproduced): on all 24 `fd-v6s` games I collected every key that ever stands in a `face`, and looked for it standing bare. The only bare uses on a card then face down are for game 9's Vesuvan Shapeshifter, which both seats had seen face up (`vis: [0,1]`), and for casts made openly (games 10 and 23). Those games hold 14 trigger causes with a `face`, 408 face-down exile rows, Ward, Hexproof, changed sizes and a face-down Forest. My tracker of hidden names is clean on the same games.
- **Ward and size changes must change the encoded input, and a changed card's input must differ from its printed self's.** No Python test does either: the `v2` tests hold no case with `ty`, `col` or `kw`. Reproduced by me: on a card in each of 9 positions of `fd-v6s` and `served-a`, read by the seat that does not control the card, changing `pt`, `kw`, `ty` or `col`, or dropping the last three, moved the encoded input every time. The code is right and the test is missing.
- **`open_picks` "on each kind of ask".** The brute-force test (`tests/test_v2_contract.py:1284`) draws `set` and `one` only. `number_out`, the rule for a number ask's holes, is named in no test. Number asks carried exclusions 135 times in `served-a` and 628 times in `random`. Reproduced by me: in `served-a` the `forced` flag equals "exactly one answer left" on every one, yes/no and number ask, no such ask had none left, and no answer stood in `out`.

*Smallest fix:* one Python test that edits `pt`, `kw`, `ty` and `col` on a frame and requires another encoding; `number` added to the brute-force test; and one fork test that exchanges the face on the trigger, exile and reveal roads. *Holds the pin:* only by the bar's letter. I would let the user waive it or land the tests first.

### 2. LOW: the "read and not barred" figures are not in the record (reproduced)

The 22:34 entry gives four counters that the bar's list does not ask for, apart from options closed whole, which it gives as 209. From the raw `served-a` frames, on the model's seat:

| Figure | Value |
|---|---|
| Actions that stood / were undone, a game | 22.86 / 17.10, so 43% of attempts are undone |
| Undos by where they were refused, a game | payment 12.43, targets 2.45, a cost's mana part 1.45, optional static 0.38, colour 0.28, empty set 0.07, exert 0.02 |
| Undos by the failed prefix's ask, a game | none, closed exhausted 8.66; targets 5.08; announcement 1.60; payment pick 1.31; optional static 0.31; colour 0.09; modes 0.03; none after a fault 0.03 |
| Attempts dropped inside an action / redo marks, a game | 0.17 / 0.15 |
| `trunc` asks by reason, 240 games | `closed_whole` 237, keyword count `span` 9, `x:coststatic` 4, `x:stack:grant` 4 |
| Payment asks with colour, convoke, delve and waterbend asks | 9.7% of the seat's 82,671 asks (7,020 payment, 929 nested, 32 sets) |
| Announcements (X, and March's exile count) in actions that stood | 93 of 945 |

**The number worth the user's eye is the first.** Version 5 undid 4,141 actions in 240 games (`O-193`'s note) and version 6 undoes 4,104. The bounds removed the X failures, but the total did not fall. *Fix:* put the table in the record. *Holds the pin:* no.

### 3. LOW: what is left of the undos is a few cards the listing leaves open (reproduced)

- Ghostfire Slice (497), Black Panther, Hope Enduring (511 in two forms), the Petty Theft text (680), the Channel lands (about 600), Fire Covenant (201), March (244) and Dargo (98) make 69% of the 4,104. Ten games hold 35% of them.
- Game 40 ask 6 offers Black Panther on turn 1 with no permanent on the battlefield. Game 36 ask 6 does the same with Ghostfire Slice, whose reduction (`IsPresent$ Permanent.MultiColor+OppCtrl`) cannot apply to an empty board.
- This is sound by the rule that unknown means open, and the bar allows it off its named boards. It costs decisions and keeps asks from being forced: the deep audit counts 1,575 of 23,150 priority asks.
- *Lesson for a network:* a pass or an undone cast at such an ask teaches affordability by trial. The undone answers are not targets, so it is waste and not a wrong label.
- *Fix, later:* read `IsPresent` on a card's own reduction, and test a split or adventure half by its own face (`tgt_open:face`, and 844 of the deep audit's 2,224 refusals at payment). *Holds the pin:* no.

### 4. LOW: one heuristic answer on the model's seat outside any server fault (reproduced)

`served-a` game 235 (also `served-b` and `restart`) has one `chooseSingleEntityForEffect` that the frame cannot hold. The heuristic answers it, it is counted as fault `record`, and no row is written (`V2Asks.java:492`, `unheld`). The record says "no callback is the heuristic's on v2's seat outside a fault", which is true only because this is named a fault. It is one in 240 games. `callbacks.yaml`'s header says a `record` fault voids a game, and this game stands. *Fix:* say so in the record and correct the header, or give the candidate a representation. *Holds the pin:* no.

### 5. LOW: smaller things

- **A nested ask without `par`** (reproduced): `random` games 13 (asks 273 and 274) and 165 (433 and 434) hold a forced `chooseColor` answered inside the recorded seat's open `payCostToPreventEffect` with no `par`, which version 5's point 1 requires. It is on the heuristic's seat, so it touches a teacher's frames only.
- **Provenance** (read): `run.json` does not record `ANVIL_EXTRA_JVM_OPTS`, so the audit and skip settings that tell arms apart are only in `workers/*/cmd.txt`.
- **Cut kinds never met by the audits** (reproduced): `set_member`, `set_none` and `set_strands` are 0 in both audits. Fork tests alone hold them, on planted bounds and on the Whir board.
- **"An ask whose answers are all excluded passes the exclusion up"** never happened in `served-a` or `random`, as far as my reconstruction shows. One fork test carries it.
- **Fixture-only self-tests** (read): 12 of the checker's 51 lines are settled only on the fixture. The report says so itself, as the bar asks.

## What I reproduced from raw frames, with programs that share no code with the repository

The one exception is the encoder check in finding 1, which runs the project's own encoder because that is the thing tested.

- Every ask is answered once, but for the last ask of a void game. Every pick and number is in range and none is in `out`.
- In `served-a`, `random`, the served audit and `play`, every whole closure falls at the option's third refusal that did not exhaust it, a closed option is not offered again in its window, no full path is refused twice, and every excluded prefix appears in `out` on replay (943 in `served-a`, 4,188 in `random`).
- After every undo with a full observation to compare, the next priority ask's observation equals the one before the action: 4,104 in `served-a`, 7,074 in `random`, 14,247 in `inner`, 10,800 in the injection arm, with no difference. Hand counts match the zones.
- All 5,818 payment picks in `served-a` actions that were not undone have a visible effect, but for 11 inside attempts marked `drop`.
- Void games equal the schedule: 87 of 87 and 114 of 114. `random` equals `replay`, `served-a` equals `served-b`, and 225 of 225 games of `restart` equal `served-a`.
- X ranges read by hand agree with the board (game 4 ask 373: Vicious Rivalry at 3 life, top 3).

## The bar, line by line

| Line | Instrument | My reading |
|---|---|---|
| Version 5's bar, version 6 checker | `wire`, `check` | Held; reads this run |
| Version 5's frozen checker | `v5check` on `random` and `served-a` | Held. Only one message is set aside, for asks with `out`, and I checked that rule myself on `served-a` |
| Writer on = off, game 98 | `check` | Held, 240 of 240. Game 98's cap is `loop:probe:…` with the writer and `loop:…` without; the comparison folds the two |
| Closure, fork tests | `V2RefusalTest`, `V2RefusalBoardsTest` | Carried, but for the number form of `open_picks` in Python (finding 1) |
| Closure, served arm | closures read | Held; rebuilt independently |
| Bounds, named boards | `V2BoundTest` | Every named board is present and judged on both sides of the bound. The judge is the session's own; the outside witnesses are the breakers' boards |
| Bounds, served arm | served audit (a separate 48-game run, not the 240) and deep audit | Held within the two gaps of `O-201`. An X range is judged one value past its top |
| Changed characteristics | `V2ChangedTest` | Fork half carried; encoder half has no test (finding 1) |
| Face-down cards | `V2FaceDownTest`, `V2ReviewCheckCTest`, `facedown` | Swap held on 24 games of the one named pair; exchange roads partly uncarried (finding 1) |
| Loop cap | `V2LoopTest`, `V2ReviewCheckB` and `C` | Carried: 255 and 256, each seat, changed, interleaved, probe-only, reason and outcome |
| New asks | `V2EffectCastTest`, `V2NamePileTest`, `V2AttemptTest`, `V2FaultRoadsTest`, `V2CheckTest`; `stock:` read | Carried; no `stock:` entry in `served-a` |
| Instruments | self-test, `ctl-aim` | Held: 51 of 51, and 81 aimed throws against 50 |
| Build 2's record | `test_changing_what_did_not_stand_leaves_every_kept_target_unchanged` | Carried on the fixture only and by no chain stage. I ran the three Python files that hold these tests: 188 passed |
| Flags off | `prove` | Held: 500 of 500, and 200 of 200 |
| Read and not barred | partly | Finding 2. The `isAI()` reading is in the record, 12-21 10:05 |

Every run in the chain names the jar's commit, a clean fork, the pool and the seeds expected, and there is one directory for each arm, dated inside the chain. The served proof compares with the pin's reference runs `rules` and `rules2`, played on `04b0f0696d`, as the lineage has done.

## What I did not check

- I ran no engine and no fork test. I read the bodies of `V2BoundTest`, `V2FaceDownTest` and parts of `V2RefusalTest`, and most other classes by name and assertion count only.
- The fork tests ran on classes compiled from the clean worktree at the jar's commit, not on the jar.
- I did not test the judge itself, nor the engine-state comparison of the undo proof: my undo check sees only what a frame shows.
- I sampled about ten games by hand. The face-down games are one deck pair, so face-down exile beyond hideaway is not shown by any game.
