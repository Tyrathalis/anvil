# An Opus instance's review of v2's wire client (2026-12-19)

Reviewed: the fork branch `v2-build1` at `b8b483bd01` (three commits on the pin `525a86a59f`) and Anvil at `7944d62`: `forge.ai.anvil.V2Wire` and `forge.anvil.V2GrpcTransport`, the server's transport and launcher (`anvil/v2/transport.py`, `scripts/v2_serve.py`), and the proof's chain and reads (`scripts/b1_wire_proof.sh`, `scripts/b1_wire_report.py`). The wire client's session launched it 12-19 as a subagent, briefed to break the client and its proof before the pin moved, as the bar of 12-19 has it. It ran about nine minutes of its own time beside the proof runs, made a worktree of its own (`../forge-wire-review`, detached at `b8b483bd01`, unedited and unbuilt by it), and played one run of 24 games (`data/runs/wire-review-replayhalf-20261219-080717`). It committed and pushed nothing. Its files are in `data/runs/opus-2026-12-19-wire/`, which git does not hold. The review below is as it gave it; the table before it is this session's check of each point.

**Verdict as given:** one claim was broken and reproduced. A `record` fault for a game the server does not hold was read by the worker as a lost session, so the game was void where the contract gives the stock answer. Five more findings were made by reading, three of them probed in a unit program: the transport's own exception path had the same fault, a close that fails is neither counted nor a void, a server stop voids the next game of an idle worker, the harness skips a game as an engine bug when a worker twice leaves for want of a server, and the stock answer at priority runs the heuristic's deliberation on the seat's own abilities. Eight gaps of the instrument are named, the largest that no fault and no loss of the schedule fell inside an action.

**The session's reading:** every finding holds as written but the sixth, which the engine's own target step answers. The proof that was running was stopped, the fork and the server were fixed (`b1d42d8011`; Anvil, the commit that carries this file), the chain got two arms' worth of new injections and five tighter reads, and every arm was run again whole on the fixed jar, as the bar says. The new inner arm then found a third kind of ask with no answer row, which the reviewer's eighth gap had predicted.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| F1. The server's `record` for a game it does not hold voids the game as `cursor` | The reviewer's own run again on the fixed jar: a replay server that holds the even games alone, 24 games (`data/runs/wire-f1-again-20261219-083424`) | Holds. Fixed in the worker (`b1d42d8011`): `record` is the fault at any count the server names, since the server reads the game no further and nothing more of it is sent. On the run again, the 12 games the server did not hold each played to a win with every row put to the answerer stamped `record` (72 to 503 rows a game), none void, and the server sent 12; the 12 it held are the recording in every record. The faults arm now leaves a game unheld on a schedule: 3 of 240, each played whole on `record` |
| F2. The transport's exception path sends `model_error` with a count of 0 | By reading, and `tests/test_v2_transport.py::test_an_error_out_of_the_servers_logic_names_the_count_the_server_holds` | Holds. Fixed: the answer names the count the server holds of the game. A worker that sent that count reads the fault; where the server had not read the ask's records the counts differ and the game is void, which is the rule for a count the two sides do not share |
| F3. A close that fails neither voids the game nor is counted | `V2WireTest.aCloseThatIsNotSentIsCountedAndAStreamThatEndedBetweenGamesCostsNoGame` | Holds. Ruled: the game stands, since every answer of it was the server's and the worker's frame is whole. The worker counts such closes and prints the count (`v2_wire`), and the restart arm now runs with `--dump` and a `received` read. In the restart arm 0 closes were lost and the server's copy is the frame in 217 of 217 games that are not void; the 24-game dry run lost 2 closes and both games stood. A close sent into a stream already ending is in no count: a reply to the close is owed before the server's copy feeds anything (`O-174`) |
| F4. A server stop also voids the next game of an idle worker | `V2WireTest.aStreamIsAliveWhileItsServerAnswersAPingAndNotAfter` | Holds. Fixed: between games the worker pings its stream and opens a new session where the ping does not come back. The restart arm's read now holds each worker invocation to no more void games than there were stops: 23 void games in 22 invocations, the most in one 2, at two stops |
| F5. Repeated session failures get a game skipped as an engine bug | `anvil/bridge/harness/orchestrator.py` | Holds. Fixed: a worker that exits 4 (no session) or 0 (the server's drain) is issued its games again and none is skipped for it. Three such exits in a row with no game played still abort the run. No test plays it; no arm of the proof brings such an exit |
| F6. The stock answer at priority may leave the heuristic's targets on the pick | `SpellAbility.setupTargets`, and `V2ControllerTest.aStockPickAtPriorityIsPlayedDownTheSeatsOwnPath` | Does not hold as feared. The engine clears an ability's targets before its target step, and an announced value is asked again. The test leaves the seat's own face as a target on the pick and the play's target is another. What the review says of the random stream and the AI's memory holds and is kept: a fault's game is no other game's twin, and the same seed draws the same |
| G1. No fault or loss lands inside an action | The reviewer's `fault_places.py` on the old dry run: 1 fault row in 465 inside an action, none in an undone one | Holds. The schedule has its own rates for an ask inside an action, and a new arm (`inner`) plays with the listing's two tests off, so the engine refuses many actions. On 240 games the faults arm has 68 fault rows inside an action and 16 inside an action the undo then took back; the inner arm has 27 and 11, and 12 games lost inside an action, 11 of them in an action the undo took back, each void all the same. Two unit tests play the two cases on a charm that cannot be paid |
| G2. The schedule reaches few callbacks and forms | The faults arm's rows by form | Holds. A rate of its own for an ask that is no priority ask and inside no action. On 240 games the rows stamped fault fall on every form the seat is asked in: `one` 14,762, `set` 882, `yes_no` 268, `order` 52, `number` 22. Most of them follow a server's `record`, after which every ask of the game is one |
| G3. Losses happen only in an answer's place | The schedule | Holds in part. A stream is now dropped as a game is opened (2 of 240, each void at its first ask) and a game is left unheld. Between games and at the hello the restart arm's stops fall where they fall, and nothing schedules them. A loss at a close cannot be seen by the worker (F3) |
| G4. The `faults` read is loose on `record` and on void games | `scripts/b1_wire_report.py`, `cmd_faults` | Holds. Fixed: the server sent one `record` exactly where the frame has one, and every row put to the answerer after it is stamped `record`, to the game's end. A void game's loss is of the kind the schedule's loss reads as at a worker, and at the ask the schedule names, which is the game's last and has no answer. 55 of 55 in the faults arm and 12 of 12 in the inner arm |
| G5. `voids` and `restart-frames` are loose | `cmd_voids`, `cmd_frames` | Holds. Fixed: void games are counted by worker invocation, and the frames are compared in every record, with the engine's ids and the order of one stats event's cards taken out. 217 of 217 games that are not void are served-a's in every record |
| G6. `received` sets void games aside | `cmd_received`, `Dumping` | Holds. Fixed: the server keeps what it held of a game whose stream ended, and the read holds it to be the start of the game's frame. 55 of 55 in the faults arm. A server that is stopped writes none, so the restart arm has 0 of 23 |
| G7. The draw clock is set far out | The chain's `-Danvil.v2.audit.clock=36000` | Holds, and is kept: the proof compares games across launches, and a clock on wall time would make them differ. In a served run the clock counts the wire's wait, so a slow server can make a draw of a game and not a void (`O-175`) |
| G8. The `open` read misses a fault that writes no stock row | The inner arm's dry run | Holds, and it was live: an ask of a charm's modes that came to a fault, where the heuristic's stock answer is no mode at all (its way to cancel) and the ask gives a least count. The fork counts it `unrepresented:` and writes no row. The read names it as a third kind, no more in a game than that count: 2 in the faults arm and 22 in the inner arm. The frame at version 5 owes a fault's row that holds no answer (`O-172`) |

## The review as given

### Review of the wire client (fork b8b483bd01, Anvil 7944d62), 2026-12-19

#### Verdict

**Claim 2 is broken (reproduced).** When the server sends the fault `record` for a game it does not hold, the worker reads it as a loss: the game is void as `cursor`, and the fault is never applied. The same happens to the `model_error` that the transport's exception path sends.

- **Claim 1 holds for every game whose close arrives, with one hole (probed).** The close has no acknowledgement. When the close cannot be sent, the game is scored and is not void, and nothing counts it. The server then never holds the game's last records.
- **Claim 3 held in my replay run.** 12 of 12 replayed games were the same in every record. One caveat: a server stop also voids the next game of any worker that was idle between games.
- **Claim 4 is partly broken.** The schedule never puts a fault or a loss inside an action, and none inside an undone action, so the undo cases of claim 2 are not exercised. Several reads also accept wrong runs (listed below).
- **Claim 5 was not attacked.** The live chain's random arm reads 240 of 240 games the same as BASE in every record.

#### Findings, most severe first

##### F1. The server's `record` for a game it does not hold voids the game as `cursor` (claim 2; reproduced)

**Where.** On the server, `anvil/v2/serve.py` `Server._fault` returns `held=game.held if game else 0`. `scripts/v2_serve.py` `Replay._fault` does the same. On the worker, `V2Wire.put` (V2Wire.java:196-199) treats a `record` whose `held != first` as a cursor loss. `first` is at least 1, because the game record is already sent. The transport ignores a GameOpen that the server refuses (`transport.py` `_loop`: `except Exception: pass  # its first ask is then the fault record`). The comment there says the first ask gets the fault `record`; in fact the game gets a loss.

**Scenario.** GameOpen raises: a header `store.check_header` refuses, a `players` entry it cannot read, or, in the replay server, a game the recording does not hold. The game's first ask is answered `record` with `held=0`. The worker voids the game as `wire_void:cursor` and drops the session. The server counts a `record` fault and the fork counts a void. A fault becomes a loss, under the wrong name.

**Reproduced.** I built a replay server over the even games of `wp-wsmoke-random-20261219-074837` (`data/runs/opus-2026-12-19-wire/replay-half/`, port 50187) and played 24 games with the wire-c jar. The run is `data/runs/wire-review-replayhalf-20261219-080717`, with my own worktree `../forge-wire-review` at b8b483bd01.
- All 12 odd games read `[v2-wire] game gN is void: cursor` with status `wire_void`.
- The server counted `ask_of_no_open_game: 12` and sent `record` 12 times.
- The 12 even games were the same as the recording in every record (`frames --skip-void`: 12/12), and `received` reads 12/12.

The unit probe `data/runs/opus-2026-12-19-wire/java/forge/ai/anvil/WireReviewProbe.java` (case 2) shows the same in isolation.

**Smallest fix.** On the server, refuse a game that cannot be opened with a sentinel that the worker reads as a fault. For example, keep a dead `Game` entry under the key with `held=1`, so that `record` comes back with `held == first`. On the worker, alternatively, accept `record` when `held <= first`. Do not patch the count.

##### F2. The transport's exception path turns `model_error` into a loss (claim 2; read, unit-probed)

**Where.** `transport.py` `_loop` builds `serve.Answer(a.game_id, a.seq, fault="model_error")` when `server.answer` raises. Its `held` defaults to 0, so the worker loses the game as `cursor` (probe, case 3). The server may also have advanced `game.held` for some asks of the batch before it raised.

**Smallest fix.** Fill `held` from `self.server.games.get(key)` for each ask. Or mark those games dead and send `record` with `held=first`.

##### F3. A failed or lost close neither voids the game nor is counted (claims 1 and 3; read, unit-probed)

**Where.** `V2Wire.end()` (V2Wire.java:155-166). When `close` returns an error, the session is dropped and `lost` stays null, so AnvilRun scores the game. GameClose has no reply. A close that `onNext` accepted into a stream that is already dying is also never known to have failed.

**Scenario.** The server stops after the game's last ask and before its close. The worker's frame is whole, and the game is scored as won. The server's `gone` handler counts the game as abandoned and holds none of its tail.

**Reproduced.** Probe case 1: `close failed: lost()=null lostGames=0 ready=false`.

**What sees it.** The restart arm runs no `--dump` and no `received` read, so the proof cannot see this case. The case is also not on the schedule.

**Smallest fix.**
- Choose a rule and write it down. One option: a game whose close fails is void, which is the simple rule and matches "never patched". The other: the close is not part of claim 1.
- Count `close_lost` in the worker's counters either way.
- If the server's copy will ever feed training, add a `Closed` acknowledgement.

##### F4. A server stop also voids the next game of an idle worker (claim 3; read)

**Where.** Between games, AnvilRun checks only `v2wire.ready()`. A stream that ended while the worker was idle is first noticed at `open`, through `send()` peeking at an `Ended`, or at the first ask. That game is then void, even when the server came back before it started.

This is consistent with "at most one void a worker a stop". It is not consistent with "voids only games in flight".

**Smallest fix.** Before `tap.start`, peek the transport's queue for an `Ended`, and reconnect if one is there.

##### F5. Repeated session failures get a game skipped as an engine bug (read)

**Where.** `orchestrator.py` (~672-700).
- A worker that exits 4 (no new session) or exits 0 on a drain is re-queued. For a drain, `_stopped()` is the harness's STOP file, not the worker's drain.
- Two such exits at the same first game make the harness write `skips.json` and print "killed its worker twice -> SKIPPED (free engine-bug repro)".
- A server outage of more than 2 minutes, or two drains, therefore skips a game silently and blames the engine.

**What sees it.** In the proof, `faults` and `voids` check `len(frames) == games`, so the arm would catch a skip. Production would not.

**Smallest fix.** Give the session failure a distinct exit code that does not count toward `crash_counts`, and count drains apart from crashes.

##### F6. Stock-answer side effects at priority are not covered (read, not verified)

`stockPriority` runs `ai.chooseSpellAbilityToPlay()`. That can set targets, `activatingPlayer` and AI memory on the chosen `SpellAbility`, and it draws from the game's random stream. The option it maps to is then played through the model seat's own procedure.

If Forge's procedure keeps targets that are already set, the heuristic's targets go in with no target ask and no row. I could not test this inside the time. The arms cannot see it either: no fault lands inside an action (gap G1).

#### Gaps of the instrument

- **G1. No fault or loss lands inside an action.** In the dry run's faults arm there are 2,433 model asks. Only 5 are inside an action (`ai > 0`), and 0 are inside an undone action. Of 465 rows stamped fault, 1 is inside an action. Script: `data/runs/opus-2026-12-19-wire/fault_places.py`. The same holds in served-a. "A fault inside a marked action that is later undone", and "a void restored by an undo still ends void", are therefore never exercised by the proof. O-119 means target and payment asks are not served yet.
- **G2. The schedule reaches few callbacks and forms.** 58 of 63 injected faults in the dry run were at priority. None was on a `number` ask, and no `invalid:range` or `invalid:count` hit a number. `--need` asks only that each reason occur somewhere. At 240 games the counts are about 10 times larger, but the spread across callbacks is the same.
- **G3. The schedule covers too few loss points.** Losses happen only in place of an answer. There is none at GameOpen, at GameClose, during the hello or reconnect, or between games.
- **G4. The `faults` read's `record` rule is weak.** It accepts any number of the fork's local `record` faults in a game where the server sent at least one. A bug that raises spurious local `record` faults, such as `s < 0` or `!opened`, passes in every such game. For void games the read compares nothing. It does not check that the loss fell at the scheduled `kind@seq`, or that the void game's last ask is the scheduled one.
- **G5. `voids` and `restart-frames` are loose.**
  - `voids` allows up to WORKERS × stops (24) void games, and never relates them to the stop times or to one per worker.
  - `restart-frames` uses `--same-play --ignore ids`. `play()` drops `mdl` (logp, temp, greedy), `obs`, events and the fault's `why`. A restarted server that answered the same picks with other log probabilities, or with another temperature, passes.
- **G6. `received` sets void games aside.** Nothing checks that a void game's server-side records are a prefix of its frame.
- **G7. The draw clock is set far out (`anvil.v2.audit.clock=36000`).** The proof cannot see wire latency pushing games onto the draw clock. Production would score those games as `draw`, which is not void.
- **G8. The `open` read misses a fault that writes no stock rows.** If a faulted declaration's stock re-run writes no row, the read reports "another" and misses the bar. That is a false alarm, not a hole.

#### What I tried that held

- **`V2Ask.takes` against `check_answer` / `open_picks`.** They agree on every form the fork writes. The only divergence is `cond.budget`, which `takes` ignores and the fork never writes; only `whole` is written. Covered: `rep` duplicates, `order` (n picks with no duplicates), `one`/`yes_no` (exactly one), number bounds, picks for a number and a number for picks, an unset answer, and unknown fault enums, which map to `invalid_reply`.
- **The transport.**
  - A stale message after a loss cannot reach a new stream, because each `connect` makes a new queue and `drop()` cancels the old stream.
  - A duplicate or wrong-seq answer is a desync loss.
  - Pings are filtered out.
  - `send()` sees an `Ended` at the head of the queue.
  - Sampling absent gives an empty logp, which the server never sends.
- **The cursor.** It holds across marks and undos, because the frame never unwrites a record. The `dead` path keeps the server's records whole to the close, so the dump equals the frame. A frame write that fails gives a local `record` (`s < 0`), which the `faults` read flags.
- **A loss in a declaration step.** `voided()` lets the step's `StepFault` out. The loop catches it and re-checks `lost()` before `faulted`. AnvilRun's status uses `v2wire.lost()`, so it does not depend on the game's flags. Every downstream scorer whitelists `won`/`draw`, so `wire_void` is never scored.
- **The replay server's byte comparison.** It compares raw bytes. The leveled comparison applies to the first and last records only, and `bytes.splitlines` cannot split a record, because control characters are escaped. A replay of a recorded run over the wire reproduced it record for record (F1's even games).
- **Server batching.** It keeps each stream's order: a non-ask item is held and run after the batch. Keys are per stream, so `gone` cannot race a new stream of the same worker.

#### Files

- `data/runs/opus-2026-12-19-wire/java/forge/ai/anvil/WireReviewProbe.java`: the unit probe of F1 to F3. To run it: `javac --release 17 -cp <jar> -d out ...`, then `java -cp out:<jar> forge.ai.anvil.WireReviewProbe`.
- `data/runs/opus-2026-12-19-wire/fault_places.py`: G1.
- `data/runs/opus-2026-12-19-wire/replay-half/`, `replay-half.counters.json`, `replay-half.dump/`, `replay-half.harness.log` and the run `data/runs/wire-review-replayhalf-20261219-080717`: F1.
- My worktree is `../forge-wire-review` (detached at b8b483bd01). It has nothing built, and you may remove it.
