# An Opus instance's review of interface version 5 as built, in Astra's place (2026-12-20)

**Doc status:** record · an independent review by an Opus instance run as a subagent with command access, read only, with the launching session's check of its findings on top. The user asked on 12-20 that Astra and Neon review version 5; Astra was refused twice by its provider's content filter, and an Opus instance took its brief by the user's standing fallback. It was told to break the instruments and to rebuild reads from the stored frames. Its report follows unedited below the rule; its brief and scripts are in `data/runs/opus-2026-12-20-v5-built/`.

## What was checked here

The instance ran 22 minutes from about 07:27, at Anvil `bdfb67f` and the pin `688e79349e`. It rebuilt six of the fifth chain's reads and each matched. Its verdict is that the frame format and the reader can carry Build 2, and that the frames should not become training data before three changes.

| # | Finding | Checked here | Route |
|---|---|---|---|
| 1 | One refused X, convoke set or delve set closes the spell for the window: 838 of 839 X casts cut at 99 refused, 428 of 435 actions with a convoke ask refused | **Holds.** The Python checker of Neon's review recomputed the same closure (4,141 undos of 9,239 actions; 1,086 of 1,091 announcements of X above 10 undone) | `O-181`, before Build 2 trains |
| 2 | A reader that gives a seat the `sg` of hidden cards passes the swap, the disclosure rule and the input scan | **Holds.** Rerun here on 10 games: the input differs in 20 of 20 seat-games and no check finds a problem | Checker (`O-192`) |
| 3 | A library place mirrored from the bottom to the top passes every check | **Holds.** Rerun here on 4 games: 5,218 places changed, no problem found. No claim is made that the real tracker is wrong | Checker (`O-192`) |
| 4 | A quarter of the model's priority answers are refused attempts and the decision record keeps them as model decisions; games mostly on `fault` rows are scored as model games | **Holds as read from the code** (`store.read_seat`, `sources.game_record`). Not recomputed here | Build 2's decision record (`O-193`) |
| 4 | Cemetery Prowler's reduction is read in a hand, and Logic Knot is offered on an empty stack because the target test skips X spells | **Not checked here** | Listing (`O-191`) |
| 5 | A loss inside an action counts its `wire_void` twice | **Not recomputed here**; the end cause the reports read is right | Proof (`O-192`) |
| 6 | The payment's early stop does not fire with floating mana or a life option | **Not checked here** | Fork (`O-191`) |
| 7 | The flags-off line was weakened by the tripwire setting | **Holds**, as Neon found | `O-188` |
| 8 | Six statements to correct | **Hold**, the record's three by a correction entry; points 12 and 15 of [v2-interface.md](../design/v2-interface.md) when the fixes land | Record, and the fixes |

---

# Interface version 5 as built: review of the frames and the proofs (Opus instance standing in for Astra), 2026-12-20

All work was read only. The runs read were the fifth chain's, on Anvil `bdfb67f` and fork `688e79349e`. Scratch scripts are in `/home/tyrathalis/.cache/claude-tmp/claude-1000/s/024804446297/scratchpad/opus-v5/` (called `$S` below; copied beside this file as `scripts/`). Run each from the repo root with `.venv/bin/python -I $S/<script> data/runs/<run>`. Earlier reviews were read only after these findings were written.

## Verdict

**The frame format and the reader can carry Build 2. The frames the controller now writes should not become training data until three named changes land.**

1. **The checker's swap must be closed on `sg`.** A reader that leaks hidden information passes the swap, the disclosure rule and the input scan in 80 of 80 seat-games (finding 2).
2. **`O-181` must be decided for X, convoke and delve.** A single refusal closes the spell for the window. In the served arm, 838 of 839 X casts whose range was cut at 99 were undone, and 98% of actions holding a convoke ask were undone (finding 1).
3. **Build 2's decision record must flag positions that did not stand, and games played mostly on `fault` rows.** A quarter of the model's priority answers were refused attempts, and the record keeps them as ordinary model decisions (finding 4).

Nothing reported by the fifth chain was shown false. I rebuilt six of its reads and each matched. What the proofs pass that is wrong is below.

## Reads rebuilt from the stored frames [C]

| Read (record, 12-20 06:25) | Reported | Recomputed | Script |
|---|---|---|---|
| Model seat's asks a game (served-a) | 323.5, 250 at priority | 323.53, 250.17 | `scan_served.py wp-v5f-served-a-…` |
| Payment source asks a game, share forced | 23.0, 34% | 23.00, 34.2% | same |
| Target asks a game; cost-part asks a game | 10.7; about 1.6 | 10.70; 1.625 | same |
| Payment dead ends and unpayable a game | 13.7 / 6.4 | 13.72 / 6.41 | same |
| Restart arm against served-a | 24 void, at most 2 an invocation, 216 equal | 24 void, at most 2, 216 equal in every record but `ms` | `same_games.py served-a restart` |
| Served-b against served-a | 240 equal | 240 equal | `same_games.py served-a served-b` |
| Faults arm and inner arm voids | 74 and 102 | 74 and 102 (`wire_void` end cause) | `endsum.py …faults… wire_void` |

I also compared two independent launches of the random seat, `wp-v5f-random` against `ck-v5f-play` (same jar, flags, pairs and chunking). They are the same in 240 of 240 games, every record but `ms` [C]. I found no other field that differs between launches. That comparison could not test a different chunking, or one game placed elsewhere in a worker's sequence, beyond what the restart arm does.

## Findings, by the cost of a late discovery

### 1. One wrong X, or one wrong convoke or delve set, closes the spell for the window. X spells are close to unplayable for the model's seat. [C]

- **What happens.** After an undo, the controller closes the whole priority option (`opt.sameAs()`, `O-181`). The X, the targets and the convoke or delve set are chosen inside the action, so a refusal closes the spell for every X.
- **Served-a.** 1,113 actions held an X ask and 1,040 were undone (93%). At the seat's next priority ask in the same turn and phase, the option was gone in **1,040 of 1,040** (`scan_reask.py`).
- **Where the range was cut at 99** (`hi=99`, always with `lo=0`), 838 of 839 actions were undone. Of those 838: 357 were refused at payment, 329 of them with X of 10 or more; 402 were refused at targeting; 79 were refused at a cost part. The 73 X casts that stood almost all had `hi` of 2 or less (`scan_x.py`).
- **Cards affected.** The worst families are Logic Knot (delve: 297 refusals in 4 games, up to 93 in one game), a convoke Chord-type search (215) and an "exile … mana value X" spell (276).
- **Convoke and delve sets are not bounded** the way payment sources are (point 15's rule covers sources only). 428 of 435 actions holding a `chooseCardsForConvokeOrImprovise` ask were undone, 425 of them before any source ask. For delve the figure is 203 of 222 (`convoke.py`). Most convoke cases are Aang's Waterbend.
- **What a person can do instead:** announce again or cancel. Whether a smaller X was payable in the 357 payment refusals is not in the frame [I]. For keyword-unread options the listing never evaluated it.
- **This is the split `O-181` asked for** ("not yet split by what was picked before them"). It should be decided before Build 2 generates its first rung, by closing at the decision prefix or bounding X and the set by the payment's rule.

### 2. A reader that tells a seat which hidden cards it has met passes the swap, the disclosure rule and the input scan [C]

- **The data.** Every hidden hand or library entry in `obs.ents` carries `sg`, the per-seat count of times each seat lost sight of the card. In 60 served games, opponent hand cards hidden from the asked seat carried `sg[seat] > 0` 1,658 times (`scan_hidden_fields.py`).
- **Why the swap misses it.** `remake()` changes `n`, `e`, `top`, `vis` and `ordv` of an unseen hidden-zone entry, but never `sg`. For unseen references in events, `fresh()` keeps `sg[seat]` deliberately.
- **The weakened reader** adds each hidden hand or library entry's `sg[seat]` to the observation and keeps `sg[seat]` on hidden event references. Using the checker's own functions: its input differs from the true reader's in **80 of 80** seat-games; the swap catches it in **0**, the disclosure rule in 0 and the input scan in 0 (`leaky_reader.py wp-v5f-served-a… 40 both`); the self-test's 22 readers do not include it.
- **What it leaks.** It tells the seat that a card in its `rest` (identified but unplaced) is in the opponent's hand and not the library. Example: `inv-0004` game 21, ask 648. Seat 1's `rest` for its opponent is [Mistrise Village, Mystic Confluence, Requiting Hex], and the single hidden opponent hand card with `sg[1]=2` is Mistrise Village (`leak_example.py`). In 775 of 974 such asks, `rest` for the opponent held three names or fewer.
- **Stronger form [I].** Where the seat's own loss counts differ between cards, a reader can name the card.
- **The true reader does not leak it.** It drops `sg`, but it does read hidden entries' `sg` to key aliases. Randomizing `sg` naively may therefore flag the true reader, and that dependency should be looked at.
- **Fix.** The remake should redraw `sg` on every unseen entry and reference, the seat's own element included, and the self-test should add this reader.

### 3. A wrong place from the top passes every check [C]

- **The mutation:** mirror every known library card's `top` (t becomes lib−1−t), so a card a seat knows at the bottom is written as known on top. 10,512 places changed in 10 games, and the seat input moved in all 10.
- **The result:** schema, `check_frame`, `knowledge`, `consistency`, `writer_rules`, the swap, `disclosure` and `input_scan` find **0** problems (`mutate_top.py`).
- **Why.** `knowledge()` holds library knowledge only across a `Shuffle`. It does not check a place against draws, reorders or insertions above it.
- **Why it matters for Build 2.** The encoder takes `top` as a number for a placed card. A tracker that miscounts places would teach the model to expect draws it will not get. A check of the top-card claim against the frame's own library moves is possible, but searches and impulse effects make it fiddly. My first attempt could not separate them, so I make no claim about the real tracker.

### 4. What Build 2 would learn from the controller [C, except where marked]

- **Refused picks are a quarter of the model's priority answers.** In served-a, 4,141 of 17,136 model-answered priority asks (24.2%) were undone (`refusal_repeat.py`). They are concentrated: the same option was picked and refused up to 103 times in one game.
- **`store.read_seat` keeps every answered position.** `sources.game_record` turns them into ordinary `by=model` decisions with the game's outcome [R]. Nothing on a `Position` says its action or call did not stand; it shows only as a later `Refused` event. The X, target and payment answers inside the undone action ride along. Build 2 must decide their weight before an outcome source runs.
- **Where the 17.25 undos a game come from:**

| Kind | a game |
|---|---|
| Payment refused before any source ask, no X | 10.84 |
| Payment refused before any source ask, after an X | 2.18 |
| Payment refused partway through | 0.10 |
| Refused at targeting with no target ask written | 3.25 |
| A cost part | 0.66 |
| A colour | 0.23 |

- **The "before any source ask" refusals are options the listing leaves open and the payment shows unpayable.** The main cards (`scan_served.py`, `knot.py`): Black Panther, an MDFC back face (`face`): 481; Ghostfire Slice, a conditional reduction (`coststatic`): 386; Petty Theft, an adventure (`face`): 316 at payment and 237 at targeting; Channel lands; Tasigur and Murktide (delve); Logic Knot offered on an **empty stack**: 253 times. The target test skips any X spell (`tgt_open:x`, 40 a game), although its target does not depend on X.
- **Cemetery Prowler from a hand** is held `coststatic`. Its reduction applies only on the battlefield (`V2Check.unread`, the loop over `host.getStaticAbilities()` with no zone test) [R]. It was refused 18 times, including with no land in play (served-a `inv-0000/0`, ask 32).
- **Games mostly played by the heuristic are scored as model games.** In the faults arm's standing games where at least 90% of the seat's non-forced rows were `fault`, seat 0 won 25 of 58. Where under 10% were, it won 0 of 29 (`fault_share.py`). The arm is fault-heavy by design. A `record` fault in production gives the same kind of game, and nothing but the end's `faults` list marks it [I].

### 5. The wire: void kinds counted twice [C]

A loss inside an action counts its `wire_void:<kind>` twice: the undo puts the cap reason back and the next ask voids the game again. Faults arm: 47 of 74 void games count 2, so the end counters sum to 121. Inner arm: 93 of 102 count 2, a sum of 195 (`voidcount.py`). The reports read the end cause, so their numbers stand. Any read or hold condition that sums `wire_void:*` overcounts by 1.6 to 1.9 times. I found no error reply counted on one side only beyond the designed `record` fan-out (server 116, fork 22,856), and no game that should have been void and stood.

### 6. The payment's early stop does not fire with floating mana or a life option [R, C example]

`V2Pay.options` ends a payment at once (`pay_unpayable`) only if `out.isEmpty()` (line 308). Floating mana or `life` in `out` skip it, and line 314 then re-opens every source (`pay_bound_closed_all`). Example: served-a `inv-0010` game 50, action 88. Black Panther needs {W}{U} and 4 more (six units) with two units makeable, and the Plains is offered (`trace_act.py`). The other partway dead ends I traced were boards the bound does not read: Reflecting Pool, and a filter land whose {1} nothing could pay. I found no source offered that the bound, by its own rule, should have closed. I found no legal payment the seat could not reach, apart from finding 1's closure.

### 7. The proofs: what each line of the 12-19 12:08 bar cannot see

| Line | What its stage cannot see | Can it fail? | Same session's instrument, self-tested? |
|---|---|---|---|
| Real frames | Fields the remake keeps (`sg`, finding 2); place errors (finding 3); a writer that wrongly marks a card visible | Yes (it failed in chains 3 and 4) | Yes. The self-test tests only its author's 22 readers and 16 broken frames |
| Tripwire | Heuristic answers filed outside `stock:`. After a dead end at resolution the heuristic pays for the seat as `fault_stock:payManaCost` (6 in served-a). The proofs review made every bucket printed; `stock:` alone is barred | Yes | Yes |
| Undo point | Asks inside actions that no injection reached in either stage: `payCostToPreventEffect` (106 non-forced inside actions in the inject arm), `specifyManaCombo` (94), `confirmReplacementEffect` (8), `chooseNumberForKeywordCost` (6), `chooseSomeType` (4) (`inact.py` against both reports). Its games are the random answerer's only. Fields the engine "rebuilt" at the next ask are listed, not barred | Yes | Yes |
| Wire | Doubled void counters (finding 5) | Yes | Yes |
| Flags off | See below | Yes | Mixed |
| Not barred: payment asks a game | The "7%" omits the colour, convoke and delve asks that belong to payments (about 9 to 10% with them), and it was read on a 40-step fit that refuses 24% of its picks | n/a | n/a |

**Two changes between the third and fifth runs:**

- **The flags-off line was weakened.** `rec-nowriter` now runs with `-Danvil.loop.trip=100000000` and `rec` with the default (`b1_check_read.sh`). The writer's recorder replaces the controller that holds the stock tripwire, so with defaults game 98 differs: a draw at turn 28 without the writer, a win at turn 29 with it. The line now shows "writer on equals writer off with the tripwire off". Recorded teacher games are not the stock heuristic's games where it loops on probes (`O-188` states the mechanism) [R].
- **The two relaxations are argued and do not weaken their lines in practice:** the fault-redo rule, and the `hides_from` gate on the void-game swap. One caveat: `hides_from` sees only `see` marks, not cards hidden by zone in an observation, so it is narrower than the rule it states [R].

### 8. Statements to correct (item 9)

1. **v2-interface point 15:** "Where the bound closes every source and shows that nothing the seat can make covers what is left, the payment ends at once." It does so only when no floating mana or `life` option is offered (finding 6).
2. **Point 12:** "so that it never hides an X that can be paid." It should add that one X refused closes the spell for the window, and that an X cut at 99 was refused in 838 of 839 actions.
3. **Record 12-20 06:25:** "The arms with the listing's tests on and off, and the arm with no writer, played their games the same in 240 of 240." It should add: "the arm with no writer ran with the stock loop tripwire off; with it on, game 98 differs."
4. **Record 12-20 06:25:** "its self-test holds in 38 of 38: every broken reader is caught." It should read "every broken reader *it lists*". A reader that keeps hidden cards' `sg` is not caught.
5. **v2-controller.md:** "A wrong 'open' costs time." In served-a it is 24% of the model's priority answers, and the attempts enter the decision record as model decisions.
6. **Record 12-20 06:25:** "Payment is 7% of the seat's asks." Source asks alone are 7.1%. With the colour, convoke and delve asks that sit inside payments it is about 9 to 10%.

## Where I differ from earlier reviews

- **Astra's design review (`O-181`)** named the closure from code. This review measures it, splits it by what was picked, and shows X, convoke and delve carry it.
- **Astra's library placeholders (item 6):** I found no leak in their count. The leak is `sg` on the entries.
- **The 12-19 proofs review's finding 1** asked for a writer-off arm. The fifth chain met it by changing the reference arm's tripwire (finding 7).
- **The Opus code review's item 7** held the number cut at 99 "by design". Finding 1 is its consequence.

## Reproduction (all under `$S`)

- **Finding 1:** `scan_served.py`, `scan_x.py`, `scan_reask.py`, `convoke.py`, `knot.py`, `tgt_refused.py`, each on `data/runs/wp-v5f-served-a-20261220-033414`.
- **Finding 2:** `leaky_reader.py <served-a> 40 both`, `leak_example.py <served-a> 60`, `scan_hidden_fields.py <served-a> 60`.
- **Finding 3:** `mutate_top.py <served-a> 10`.
- **Finding 4:** `refusal_repeat.py <served-a>`, `fault_share.py data/runs/wp-v5f-faults-20261220-040650`.
- **Finding 5:** `voidcount.py` on the faults and inner runs; `endsum.py <run> wire_void`.
- **Finding 6:** `trace_act.py <served-a> inv-0010 50 88`; `trace_act.py data/runs/wp-v5f-random-20261220-030623 inv-0008 42 400`.
- **Undo coverage:** `inact.py data/runs/cp-v5f-inject-20261220-020623`.
- **Launch comparisons:** `same_games.py <A> <B>`.
