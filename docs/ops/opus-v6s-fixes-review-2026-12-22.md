# Opus review, 2026-12-22: the four fixes made after the proof chain `v6r`

**Doc status:** record · an independent review by an Opus instance (a subagent with command access and worktrees of its own), run beside the proof chain `b1-v6-proofs-v6s`. It was briefed to break the four fixes of the record's 12-22 16:31 entry. Its report follows unedited below the rule, with the launching session's decision on top.

## What was decided here

**The chain goes on.** The one defect is in the undo proof's instrument and cannot occur in play. The chain's `ctl` stage plays the jar and the seeds of `ctl-proof-v6spre`, which passed. The reviewer's one-line fix and its test go into the fork's next change, and not into the running chain's worktree (`O-192`). Its findings were read and not run again here.

The scripts and the patch are in `data/runs/opus-2026-12-22-v6s/`. The worktrees are `../forge-v6s-review` and `../anvil-v6s-review`.

---

# Review of the four fixes of 12-22 (Anvil d96ae92, fork c0cfeea3ae)

**Verdict: do not stop the chain.** One real defect was found, in the undo proof's instrument (fix 2). It cannot occur in play and it did not part the arms in the 240 `ctl` games. The chain's `ctl` stage plays the same jar file, seeds and default settings as `ctl-proof-v6spre`, so it should pass again. Nothing that blocks was found in fixes 1, 3 and 4.

S = /home/tyrathalis/.cache/claude-tmp/claude-1000/s/820914161562/scratchpad. "Ran" and "read" say how each point is known.

## Findings

### 1. MEDIUM (proof only): an attempt the proof injected into drops good exclusions in the inject arm alone (fix 2)
- **Cause of the residual `prefix_mismatch` (ran).** Your guess is right. I replayed the exclusion scopes of the four games that count it (42, 55, 113, 233) from their frames and the `refused/` files (`S/emu2.py`). It finds 6 mismatches: 2, 1, 2 and 1. All 6 are in an attempt whose own refusal was recorded as `?`, that is, one that went on past an injection after an earlier natural refusal of the same option.
- **Mechanism (read).** `fail()` now returns early for such an attempt. But `V2Asks.exclude` still calls `outAt` at each ask after the injection, gets null, and calls `ex.drop()`, which clears the earlier refusals' prefixes. The oracle arm skips the attempt and calls `replay("?")`, which drops nothing.
- **It can part the arms (ran, on V2Excl alone).** My test `reviewAnInjectedAttemptsMismatchPartsTheArms` in the review worktree: refusal A, injected attempt B, attempt C. The oracle offers C `out=[[0]]` and the inject arm offers `[]`. No full game was seen to part.
- **Why the run passed.** An option closes at its third refusal, so the arms part only where C stands or closes differently. In `ctl-proof-v6spre/refused`, 300 option-windows hold a `?`, 20 of them after an earlier prefix, and none of the 20 is left short of a third refusal (`S/scan.py`). It is a matter of these seeds: other seeds or a changed jar could miss the bar.
- **Not in play (read).** `injected()` is called at four places in V2Controller. Three are reached only with a `proof` set, and `land` needs `armed`, which only a proof sets. With no proof both new flags stay false. `prefix_mismatch` was 0 in the v6r wire checks.
- **`ctl-aim`.** The v6r aim run recorded no `?` at all (ran, grep), so this path was not met there. That run used the old jar.
- **Fix for the next jar (ran).** In `V2Excl.outAt`, `if (inert)` becomes `if (inert || injected)`. It must be `injected` and not `wentOn`, since the first ask after the injection is matched before it is recorded. With it 29 of 29 tests of the three classes pass, my test included; without it only my test fails. Patch: `S/review-fork.patch`. After it, `prefix_mismatch` should read 0 in `ctl` and could be made a bar.

### 2. LOW: the swap does not vary what another seat's action holds back unless that action is undone or hides a card (fix 1; older than the fix)
- Planted readers, new remake, 6 games of the v6r `faults` arm, 12 seat-games (ran, `S/leak2.py`):

| Planted reader | Input differs from the true reader's | Of those, caught |
|---|---|---|
| gives the frame's id of the other seat's action | 12 | 12 |
| names the hidden cards in it | 4 | 4 |
| does not hold its events back | 5 | 4 |
| tells the kinds of its held events | 12 | 7 |
| tells at the game's end what is still held | 2 | 0 |

- The last three pass where the remake leaves the action's events as they were. For committed actions these are mostly events the seat gets later anyway, so this is a gap in the check and not a leak found.
- The old remake flagged the "kinds" reader everywhere, but only through the artifact that also flagged the true reader.
- Cheap improvement: have the remake drop or vary the events of another seat's action that is still open at the frame's end.

## Fix by fix

**1. `remake`: the claim holds (ran and read).** `SeatView` learns an action's owner from the `dec`. With the old number left there, the remade frame's events had no owner and were not held back; on the real frame they were. On 16 games of the `faults` arm the true reader passes 32 of 32 seat-games with the new remake and 29 of 32 with the old. The 3 old misses are all games with events in the other seat's unclosed action. On the hidden-name and no-hold-back readers the new remake catches what the old did (13 and 16 of 32 each on 16 `ctl` games; 16 against 17, and 8 each, on `faults`, where the old one's misses include the artifact).

**2. UNATTRIBUTED: apart from finding 1, sound (read).** Every injection the attempt can go on from calls `injected()`. The refusals at the action's end (a waiting throw that lands there, `stood`) do not, and need not, since no ask follows. `refused` counts the same in both arms. In a nested scope a refusal after the injection excludes nothing, so the same set may be offered again, bounded by the re-ask limit. `forget` leaves `wentOn` set, which is the safe side.

**3. Excluded fault answer: no other road found.**
- Ran: `check_answer` over every fault row of two v6r arms (`S/bare.py`). `inner`: 25,337 rows, 2 illegal, both `chooseModeForAbility` with `out` (games 0 and 83), the two the fix is for. `faults`: 22,871 rows, none illegal.
- Read: a step fault writes no answer; a priority fault picks only among the options offered; a declaration's fallback rows carry no `out`; set and number answers outside the range already write none.
- Readers: rows with no answer were already common (3,320 and 3,819 in those arms). I stripped the two bad answers and read the games again (ran): `check_frame` is clean, the swap passes for both seats, and `store.SeatReader` reads both. `b1_wire_report.py` reads such a row by `by` and `why` and tests for `ans`; `sources.py` counts it `answerless`; `v2_serve.py`'s replay declines any row not by the model (all three read, not run on a stripped frame).
- `fault_excluded:` does not match the `fault:` prefix the end record's faults are built from, so no fault is counted twice (read).

**4. `loop:probe:` read as `loop:`: hides nothing in its one use (ran and read).** `Census` adds `probe:` only where a frame is written, so the unwritten arm cannot hold the distinction. On the v6r pair the new read gives 240 of 240 and the old 239, game 98 alone, whose status, turns (28) and windows (903) agree. `rows` should not be used to compare two written arms, where the two names differ in meaning (ADR-0147 voids one).

## The new tests
- The two Python tests pass (ran). By reading, each fails without its fix.
- The three fork classes pass at c0cfeea3ae but for my added test (ran). I did not re-run the new fork tests against the old code.
- `aRefusalWhosePathWentOnPastAnInjectionExcludesNothing` tests what it says, but starts from an empty scope. It never has an earlier refusal before the injected attempt, which is finding 1.

## Not done
No games were played, and the fixed fault road was not seen in a full game. The chain's own results were not read; at 17:21 it was in `prove` and `audit` with no stage missed.

## Left in place
- /home/tyrathalis/Everything/Projects/forge-v6s-review: two uncommitted edits, the test and the one-line fix.
- /home/tyrathalis/Everything/Projects/anvil-v6s-review: unchanged.
