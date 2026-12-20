# An Opus instance's review of interface version 5's proofs (2026-12-19)

Reviewed: the proof chain of interface version 5 (`scripts/b1_v5_proofs.sh` and the scripts it runs, with `scripts/v2_frame_check.py` and the contract's checks), against the bar of the running record's 12:08 entry, and the outputs of the chain's second run (`b1-v5-proofs-v5b`, on the fork's `4837a03196`). The session that built version 5 launched it 12-19 at 16:56 as a subagent, briefed to break the proofs and not to confirm them. It ran 11 minutes, read only, and wrote its scratch programs outside the tree. The served, faults, inner and restart arms had not run at version 5 when it read, so its findings on them are from the code and from version 4's outputs.

**Verdict as given:** one line of the bar has no instrument, and five reads are weaker than the line they stand for. Nothing the proofs had reported was shown false.

**The session's reading:** every finding holds as written. Findings 1, 3, 4, 5, 6 and 7 are faults of the instruments and not of the jar, so they are fixed in the scripts and the reads are taken again on the games the chain stored, with one arm added for finding 1. Finding 2 needs a stronger judge inside the fork and is routed (`O-187`); it does not hold the pin. The reads were taken again in the chain's fifth run (`b1-v5-proofs-v5f`, on `688e79349e`, 12-20), which met every line of the bar ([record](../design/m14-running-record.md), 12-20 06:25).

## The session's checks

| Finding | Reading | Result |
|---|---|---|
| 1. The bar's line "recorded heuristic games with the writer on are the games with it off, 240 of 240" is read by no stage: the check read's two recorded arms both write frames | Holds. The recorder changed in version 5 | An arm with no writer is added to the check read and barred against the recorded arm |
| 2. The check read cannot see a payment option closed wrongly where the heuristic cannot pay it: the judge of a closed option is the heuristic's payment, and only an option that stood counts | Holds as a limit of the read. That the heuristic is a weak judge is argued and not shown: its failures on open options may be options that cannot be paid | Routed, `O-187`. A stronger judge is a change to the fork |
| 3. The tripwire bars `stock:` alone, and a heuristic answer on the model's seat is also filed `fault_stock:`, `void_stock:`, `coverage:` and `probe:` | Holds. The six `fault_stock:payManaCost` it found in the random arm are payments outside an action that reached no source, which the design gives the heuristic | Every bucket is printed, and the arms with no fault schedule are barred on them |
| 4. The frame checker parses `par` and `need` and enforces little of either, and its self-test breaks neither | Holds | Rules and their mutations are added where the frame can decide them |
| 5. The faults read skips void games, and its row count is a lower bound | Holds | The read covers void games but for the ask a game was lost at, and counts rows the fork never counted |
| 6. The undo proof asks for one injection in all, and 2 landed at a cost-part ask | Holds | A least count for each kind of ask is read and printed |
| 7. A seed with no fork has an empty hash on both sides of the forkcheck; the served proof's pattern takes any N of N; the checker passes a run with no frames | Holds, minor | Fixed with the rest |

## The reviewer's report

### 1. One line of the bar has no instrument: writer on against writer off, 240 of 240 (read)

- **The bar line:** under "Flags off", "Recorded heuristic games with the writer on are the games with it off, 240 of 240."
- **What the chain runs:** no stage of `b1_v5_proofs.sh` reads it. `b1_prove.sh` runs the forkcheck and the served proof, and neither runs any of v2's code. `b1_check_read.py same` compares `rec` with `rec-off`, and both arms run with `-v2frame`; only the listing's tests are toggled. So the recorder is never compared with plain heuristic play at version 5, and it changed in version 5.
- **Partial evidence it would pass (reproduced):** the result rows of `ck-v5b-rec` and `ck-v5b-rec-off`, all fields but `ms`, match the older writer-off run `b1-ctl5-off-notrip-20261218-091401` in 240 of 240. That run has the same pairs, seed base and decks, on an older jar. Result rows are a coarse test.
- **Smallest fix:** an arm with both seats heuristic and no `-v2frame` on the same jar, barred on its result rows against `rec`.

### 2. The check read cannot see a payment option closed wrongly (reproduced from `check-v5b/sum-audit.txt`; read in `V2Controller.trial`)

- **How the audit decides:** `trial()` plays each option under the probe, so the heuristic pays and the heuristic's mandatory targeting aims. A closed option the heuristic cannot pay reads as outcome `pay`. Only `stood` counts as a fault.
- **The heuristic as a judge:** it failed on 1,768 of 5,176 (34%) of the options the bound left open. Every closed payment option tried ended as refused by the heuristic: 13,375 and 1,151 at `pay`, 351 at `announce`, 40 at `none`. Version 5's seat pays source by source as a person does, which is a stronger payer than the judge.
- **Coverage:** 25,157 closed options were tried of 204,742 closed, about 12%, at an audit rate of 4.
- **Smallest fix:** in `trial()`, for options closed by the payment test, pay with the seat's own payment and a search over the source asks, or many seeded random answerers, before writing `pay`.

### 3. The tripwire reads only `stock:` (reproduced)

- `cmd_asks` bars `stock:` alone. The controller also files heuristic answers on the model's seat as `fault_stock:`, `void_stock:`, `coverage:` and `probe:`, and none is printed or barred.
- The random arm `wp-v5b-random-20261219-143325` has no wire and no faults, and holds 6 `fault_stock:payManaCost`, in games 30, 49, 78, 109, 161 and 171. Each is a payment that reached no source before any ask (`pay_rest_stock` and `pay_failed_unmarked`), which runs the heuristic's payment through the fault's path. No `dead_end` redo was written in these games.
- Every decision under a stock call is uncounted: the count is taken at the outermost stock call alone.
- **Smallest fix:** print every bucket; bar `fault_stock:`, `void_stock:` and `coverage:` in arms with no fault schedule, allowing `fault_stock:payManaCost` up to `pay_rest_stock`.

### 4. The frame checker only parses `par` and `need` (reproduced by mutating the random arm's frames)

- **Accepted:** every step of a call given another earlier call of the same seat as its parent; `par` dropped from every step of a call; a payment ask's `need` altered; a model's answer relabelled `by: fault` with its answer removed.
- **The cause:** the call rule checks only that `par` names some earlier call and is the same at every step. No rule reads the value of `need`.
- **Caught, for comparison:** a wrong `catt`, a dropped `need`, a swapped `step`, a redo whose `why` changed, a `whole_refused` count off by one.
- **The self-test** breaks no `par` and no `need`.
- **Smallest fix:** require `par` to be the innermost open call when a call opens; require `need` never to grow between steps of one payment call; add both mutations to the self-test.
- **Related:** the checker and the reader treat a `dead_end` redo as they treat `refused`, though the design says a `dead_end` call's answers were applied. No frame of the run holds one.

### 5. The faults read skips void games and has no upper bound on fault rows (reproduced on version 4's outputs)

- `cmd_faults` skips void games, so "every fault has a row" is not read on 55 of 240 games of version 4's faults arm and 12 of its inner arm.
- In `wp-wire-d-inner-20261219-094426`, 4 void games hold 6 faults that fork and server both count with no `fault` row (games 36, 114, 116 and 145). All sit at the ask the game was lost in, after re-asks, so they are probably benign; the read cannot tell them from a dropped row.
- The row check is a lower bound, so a spurious `fault` row passes it and passes the checker.
- **Smallest fix:** run the row check on void games, leaving out the lost ask; bar rows whose reason the fork never counted, but for a declaration's.

### 6. The undo proof barely touches cost-part asks (reproduced from the inject arm's frames)

- The bar asks for one injection at the least, over every kind of ask.
- Payments and targets are well covered: before a thrown undo the action's last ask was a payment's source ask 353 times (after one source 241, after two 92, after three or more 20), a target ask 201 times, and the action's first ask 467 times.
- 2 injections landed at a cost part's ask, of about 300 cost-part asks the model answered.
- **Smallest fix:** a least count for each of payment, cost and target, or a plan weighted toward cost-part asks.

### 7. Minor

- The forkcheck's 500 of 500 includes one seed with no fork, whose hash is empty on both sides.
- The served proof's pattern accepts any N of N, games set aside by the null included; none are set aside today.
- The frame checker without its self-test says "no problem found" and exits 0 on a run with no frames.

### What the reviewer attacked that held

- **The undo's `unclean` count** comes from the undo's own list of problems and can be other than zero.
- **The oracle arm differs in what it executes:** it takes no mark and plays no refused action, and its skips equal the inject arm's refusals, 11,462 on both sides. A defect in taking a mark or in undoing one cannot be shared by the two arms.
- **The undo comparison covers enough:** the state digest at every new priority ask, the status, the result row but for the time, the id counters, the statics in common, and a digest at each re-ask checked against the mark, with a walk of the whole state at every fifth mark.
- **Injections land at varied steps of a payment.**
- **The frame checker refuses** a wrong `catt`, a dropped `need`, an unknown step, a redo whose reason is wrong, a wrong count of calls refused whole, a forced mark on an ask of several answers, every broken mark its self-test lists, and an answer that is no fault's and has no `ans`.
- **Replay, served-b and restart** are comparisons of bytes, and a dropped game is caught by the count of frames.
- **Fault counts** are compared for each game on both sides.
- **Flags off:** the forkcheck compares the new jar with the stored baseline of 12-15 and the served proof with stored runs, so the two sides are never one jar. Version 5's commits touch no engine file outside v2's package but a printout of the wire's.

### What the reviewer could not check

- No served, faults, inner or restart arm existed at version 5.
- Whether the heuristic's mandatory targeting can decline where a legal target exists.
- The fork's hand-built tests.
