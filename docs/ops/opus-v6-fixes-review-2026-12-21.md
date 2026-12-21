# Opus review, 2026-12-21 (10:42): interface version 6 since the 12-20 reviews, and the audit of its payment bounds

**Doc status:** record · an independent review by an Opus instance (a subagent with command access and a fork checkout of its own, in which it built and ran tests), with the launching session's check of its findings on top. The user asked for it on 12-21 beside Astra's and Neon's. It was asked to write an unsound bound the audit would pass. Its report follows unedited below the rule.

## How it ran

It ran for 17 minutes to 10:42 at Anvil `f74b9aa` and the fork worktree `../forge-v6b-opus` at `f2a8872e96`. It wrote `V2OpusAuditPowerTest.java` and a weakened `V2Pay` rule that is off unless a flag is set, both uncommitted in that worktree and copied to `data/runs/opus-2026-12-21-v6-fixes/`.

The three reviews of 12-21 had one brief in three wordings: the fixes to the 12-20 findings, the four points built last, the payment bounds, the audit as an instrument, how the seat is told apart, and misstatements. The other two are [Astra's](gpt-v6-fixes-review-2026-12-21.md) and [Neon's](neon-v6-fixes-review-2026-12-21.md). Two Opus checkers tested the claims on boards in fork tests of their own; their tables are `check-a.md` (Astra's and Opus's board claims and the audit's three lines) and `check-b.md` (Neon's claims) beside the briefs.

## What was checked here

**Its verdict is to hold the proof chain and to read no pass of the audit as showing the bounds sound, and the checks agree.** Its reading of one of the three live lines as perhaps real is refuted.

| Opus's finding | Checked here | Route |
|---|---|---|
| The judge's seeds take the same first answer on a menu of 2, 4, 8 or 16; a weakened bound passes the audit (1) | **Its tests pass as claimed** by its own run, and Astra recomputed the seeds independently. The seed constant was read here | Instrument (`O-201`) |
| Three `JUDGE_UNSOUND` lines in the live run, and the report passes them (2) | **Holds** (read here; the run ended PASSED with the three lines) | Instrument (`O-201`) |
| The Insidious Fungus line may be a real cut through restricted mana (2) | **Refuted** (J1): the cut was inside an activation that could not complete | Instrument (`O-201`) |
| The short rule excludes a payable X on Eldrazi Temple (3) | **Reproduced** (O3), with the source bound off under Mycosynth Lattice | Fork (`O-181`) |
| `payable()` removes yes answers that no audit judges (4) | **Mechanism reproduced** by the second checker (N8) | Fork and instrument (`O-197`, `O-201`) |
| The cut audit keeps the first cut, counts no cut in a refused play, and reads `threw` and `stop` as sound (5) | Read here in part; the kept cut is J1's Fungus line | Instrument (`O-201`) |
| Point 16 may drop positions that stood (6) | **Reproduced in the reader** (A8, N10) | Python (`O-193`) |
| `isAI()` is true inside a heuristic answer; a game copy builds a live controller (7) | The first is **read here and holds**; the second is **reproduced in mechanism** (N13) | Record, `O-204` |
| Its misstatements (8) | Read, not each tested | `O-205` |

---

# Opus review, 2026-12-21: interface version 6 since the reviews of 12-20, and the audit of the payment bounds

Fork checkout `forge-v6b-opus` at `f2a8872e96`; Anvil at `f74b9aa`. Marks: [R] read in code or files, [C] recomputed or reproduced by a test or script I ran, [I] inferred.

## Verdict

**Do not send `v2-v6` to its proof chain as it stands, and do not read a pass of the live deep audit as evidence that the bounds are sound.** The bounds themselves look much better than on 12-20. I found one more way they exclude a payable answer (finding 3). The real problem is that the instrument the chain's line on the bounds rests on is much weaker than the record says.

- The judge's random plays are nearly deterministic. On any menu of 2, 4, 8 or 16 answers, every judged play takes the first answer at its first ask.
- The cut audit never counts a cut answer that was taken and then refused, so a pass cannot tell "sound" from "never tried".
- The report's `--require` bar does not read the judge's lines at all.
- The live run already holds 3 `JUDGE_UNSOUND` lines in 132 games, and the bar would still print PASSED.

The chain can go after these named changes:

1. **Decorrelate the judge's seeds.** Mix each seed with the option and the ask, or use `SplittableRandom`. Walk every ask with at most a few answers whole.
2. **Count every cut answer the audit takes, by kind.** That gives each pass a denominator.
3. **Make `b1_check_read.py sum --require` fail** on `judge_unsound`. It should also report `judge:*>threw`, `>stop` and `>nomark`.
4. **Attribute the 3 live `JUDGE_UNSOUND` lines** (finding 2).
5. **Tighten N8's `short_`.** A card with more than one mana ability, or one whose ability makes a variable or restricted amount, should leave the failure to the last pick.
6. **Audit the bounds used outside the priority listing**, or name them as unaudited in the bar. These are `payable()` at optional costs, `payOrNot` and `confirmTrigger`.

Then run the audit again. Items 1 to 3 are each a few lines.

## Findings, in order of what a late discovery would cost

### 1. The audit's judge has almost no power at the margin, and its tests cannot show it [C]

`judgeAll` (`V2Controller` ~935) plays each option under `V2Judge.seeded(0x5eedL * 1000003L + k)` for k = 0..7 (0..15 for an open X option with the cuts read). Those seeds are consecutive. `java.util.Random` scrambles a seed only by XOR, so the first draws of consecutive seeds share their high bits. I recomputed the first `nextInt(n)` of the 16 seeds (`scratch/Seeds.java`):

| n (answers at the ask) | first answer drawn, k = 0..15 | distinct answers in the 8 closed-option plays |
|---|---|---|
| 2, 4, 8, 16 | **0 every time** | 1 |
| 3 | 1 1 2 0 1 0 1 2 · … | 3 |
| 7 | 5 3 3 4 4 1 1 2 · … | 5 (never 0 or 6) |
| 13 (a number range capped at 13) | 8 6 6 7 7 4 4 5 · … | 5 (X tried only at lo+4..lo+8) |

So the first ask of every judged play with a two-answer menu takes answer 0, on every seed, at every audited ask of every game. The same holds for a two-source payment, a yes/no, or a two-target ask. On the second ask, n = 2 gives only the pairs (0,0) and (0,1). The "eight seeds" are close to one or two distinct plays. The fork's tests of the cut audit (`theCutAuditSeesASourceCut` and the other two) use `V2Judge.Walk`, which enumerates whole. The audit uses `seeded`, so no test measures the audit's power.

**A test where the audit passes an unsound bound.** I wrote `V2OpusAuditPowerTest` (copy beside this report, uncommitted in the checkout) and a weakened rule (`V2Pay-weaken.diff`, off unless `-Dopus.weaken=filter`). Under that rule a source whose ability costs more than its tap is never offered, and a plain source always is.

- **The board:** an Island and then Mystic Gate; Academy Loremaster ({U}{U}) in hand. The only payment is the Gate's filter first, its {W/U} paid by the Island.
- **The real bound is sound here.** It offers only the filter [C].
- **The weakened bound cuts the filter.** The live seat is then offered only the Island and cannot cast the spell.
- **The walk finds the cut answer that stands:** cut `pay_source:{W/U}, {T}: …` → stood.
- **The audit misses it.** `judgeAll(…, cuts)` returns `refused`, the audit counts `judge:open>refused=1` with no `judge_unsound`, and the heuristic's trial stood. An open option's trial that stands is no fault, so the audit passes the unsound cut. Both tests pass [C].
- **A closure is partly backstopped.** With the option marked closed (`pay:colour`), the judge again refused it on all 8 seeds. Here the heuristic's trial caught it (`audit:pay:colour>stood`, `audit_ask:unsound`). Such a closure is caught only where the heuristic can pay. Where it cannot (its sacrifice and life guards, its order of sources), only the degenerate judge stands between it and a pass [I].

**Why this matters most.** A bound errs at the margin: an exact X, or a board that pays only in one order. That is where a random play rarely succeeds, and these seeds make that worse. The 12-21 entry's "none found a payable answer closed or cut" and V2Judge's doc ("a random answer of each ask") both overstate what was judged.

### 2. The deep audit already has three `JUDGE_UNSOUND` lines, and its bar would not fail on them [R][C]

I streamed the 132 games listed so far (`scratch/stats.py`, output `scratch/live-stats.txt`). They hold `judge:open>cut:pay_source` 3 times and `judge_unsound` 3 times.

- **What the bar reads.** `b1_check_read.py sum --require` counts as faults only closed `audit:` trials that stood, `shut_pick_stood` and keyword counts over the bound. Its `PREFIXES` do not include `judge`, so the judge's lines are never read. The 10:05 entry's bar, "no line is … `JUDGE_UNSOUND`", is enforced only by someone reading `faults-audit.txt` by hand.
- **Two lines** (inv-0016, game 82, Arcum's Astrolabe, cost {S}) cut Seat of the Synod's {U} and Darksteel Citadel's {C}. That is sound: neither makes snow. Two Snow-Covered Islands were on the seat's battlefield. These are probably instrument false positives [I]. A non-snow source tapped for {S} leaves its mana floating, `pool.totalMana()` changes, so `moved` is true and the cut is counted. The play then stands on a snow source. `f2a8872e96`'s rule "counts where the pick moved the payment" overcounts in this direction.
- **One line** (inv-0007, game 38, Insidious Fungus at turn 12) cuts Talon Gates' "{1}, {T}: Add one mana of any color." with GG and 2 left. Castle Garenbrig was on that battlefield; its six {G} may be spent on a creature's ability, and the Fungus is a creature. This may be a real unsound cut, through the bound's reading of restricted mana [I]. It is unattributed and should be reproduced on a board before the chain.

### 3. N8's "short" rule excludes a payable X where one land has two tap-alone abilities [C]

`V2Pay.short_` (`3eb613ee7d`) calls a dead end "short whatever the order" when everything left is generic, every mana card is tapped, and every mana ability costs a tap alone. One card can hold two tap-alone abilities that make different amounts, or the same amount under different restrictions. Eldrazi Temple is one: {C}, or {C}{C} for colorless Eldrazi. Its siblings are Shrine of the Forsaken Gods and the like.

My test `n8CallsShortAPaymentAnotherAbilityOfTheSameLandPays` puts down Eldrazi Temple, a Forest and Mycosynth Lattice (a conversion, so the source bound is off: `pay_unbound:convert`), with Endless One in hand.

- The walk pays X=3 with Temple's {C}{C} and the Forest.
- The seat picks Temple's {C}, then the Forest, and reaches a dead end with {1} left.
- The payment is counted `pay_short` and `excluded_prefix`, and the re-asked X carries `"out":[3]`.
- So the frame teaches that X=3 was wrong when the wrong answer was the source pick.

With the bound on, the bound cuts Temple's {C} (`pay_source_closed`), so the case needs a board where the source bound is off [C]. Those boards occur: conversions, and wherever `rest` reads wrongly. Eldrazi Temple is in 4 live decks and the precon pool, and Shrine and Endless One are in the precon pool [R].

The fix: require each mana card to have a single mana ability, or every ability of a card to make the same unrestricted amount.

### 4. Bounds outside the priority listing are never audited [R]

The audit runs only at the seat's priority listing. `payable()` (`V2Controller` 1679) also removes yes answers in three places:

- **Optional costs**, such as kicker (1120);
- **`payOrNot`** (1725): `payCostToPreventEffect`, combat costs and costs during a roll. Mana Leak, ward and the "unless pays" costs go through here;
- **`confirmTrigger`** (1844): it returns false with no ask, `cannot_pay:confirmTrigger`.

No judge plays these, and the bar does not mention them. It uses `V2Check.rest` with `keys(… 0)`, and its reducer guard only says yes. That direction is conservative, but it is the same `rest` the audit has judged only at priority.

### 5. What the cut audit can and cannot show [R][C]

| Question | Answer |
|---|---|
| Independent of what it judges? | No. The judge runs the seat's own `V2Pay.options`, `activate`, the merge of alike sources, `convoke` and its colour sub-asks, `V2Opt.sources`, and `isManaAbilityFor`. It turns off only the cut. A defect in enumeration or activation is shared, and the judge will agree with it (Astra §2 said so on 12-20; it still holds). |
| The heuristic's trial | It pays with the AI's guards and order. It catches a closure only where the heuristic pays it, and it never catches a cut, because an open option that stands is no fault. |
| "A source cut counts only where the pick moved" | It no longer counts refused activations and `reflect_none`. It still counts a pick whose mana only floats, unused (finding 2). Only the first cut of a play is kept (`CUT[1]`), so a benign first cut masks which cut stood. |
| A denominator | None. A cut answer taken in a play that was refused is not counted, so a pass cannot show that set, delve, keyword-count, colour or announce cuts were ever exercised. The live run has 3 cut lines, all `pay_source`, and no count of how often any cut kind was tried. |
| Asks never tried | A relisting after an undo (`!wasAgain`); land plays (counted "stood" untried); asks off priority (finding 4); X values above lo+12 except boundHi+1 (`NUMBERS` = 13); the first answers of power-of-two menus beyond index 0 (finding 1). `judge:*>threw` and `>stop` are read as sound. |
| "Tried whole" | `audit_asks` counts an ask whose options were each judged 8 or 16 times, not an ask whose answers were enumerated. The cap was not hit in the live run (no `audit_capped`). |
| What was judged in the live run (132 games) [C] | Median last turn 18 (quartiles 16, 18, 23; max 46). Priority asks with more than one option, by the seat's battlefield size: 0–4: 11,058; 5–9: 11,499; 10–14: 5,839; 15–19: 2,095; 20 or more: 1,174 (3.8%). Judge lines: 17,051 `pay:count`, 1,282 `pay:colour`, 9,801 `tgt:targets`, 534 `tgt:modes` refused; 3,030 open stood, 1,371 open refused; 93 X options. A pass would show that no closure stood under the heuristic or a judge biased to first answers, on boards mostly under 15 permanents. It would not show soundness at the margin, nor of any cut kind but sources, nor of the bounds off priority. |

### 6. Point 16 drops positions whose answers took effect [R][I]

At a dead end with no mark (a payment at resolution), `V2Pay.pay` writes `redo(call, "dead_end")`, and the heuristic pays the rest; "what was paid stays paid". `store.py` marks every ask of a redone call `unstood` (`call == r["call"] and s <= r["s"]`), so `game_record` gives these positions no row. Their sources were tapped and spent in the game, so positions that stood are dropped with the refusal. In the other direction, a redo marks only its own call. The asks of child calls inside the refused attempt, such as a filter's nested payment, keep their rows unless a `drop` covers them. I did not build a frame to confirm either direction.

### 7. How the seat is told apart (item 5) [R]; the code sweep was a delegated read that I spot-checked

- **The 10:05 reading is right that `V2Controller.isAI()` is false**, through `V2Base extends PlayerController`.
- **It misses that `stock()` swaps in the heuristic's controller** (`dangerouslySetController(ai)`, `V2Controller` 322–330). Every engine and heuristic call made inside a stock answer sees `isAI()` true, and outside one false. A site therefore takes the AI's branch or the person's depending on whether it is reached inside a heuristic answer, the audit's trial and the fallbacks at a fault among them. "The seat takes the person's branch wherever the fork tests it" holds only outside `stock()`.
- **A copy of the game reuses the seat's lobby player.** `GameCopier.clonePlayer` (forge-ai `simulation/GameCopier.java` 402) keeps any `LobbyPlayerAi`, and `V2LobbyPlayer extends LobbyPlayerAi`. A copy therefore builds a new `V2Controller` with the same answerer. `live()` tests only `V2Probe.on()`, so asks from a lookahead or Monte Carlo copy would reach the real answerer and its random stream. This is latent: neither has run in this era, but it must be closed before either runs against a v2 seat.
- **Monte Carlo does not model the seat.** `FlatMonteCarloPicker` 3271 skips priority for a non-`PlayerControllerAi`, so a Monte Carlo opponent treats the seat as a passer.
- **The 49 `forge-ai` sites and `O-200`** stand as the record says. An `AnvilRun` seat named `-mc` that is v2 exits fatally (1248).
- **Not reached in either pool's games:** the GUI's class tests (`HostedMatch`, the draw-offer coordinator, an unguarded `(LobbyPlayerHuman)` cast in `YieldController`). AnvilRun builds a `Match`, not a `HostedMatch`.

### 8. The fixes to the 12-20 findings (item 1), at the depth I reached

- **N8 (`3eb613ee7d`)** leaves a payable X excluded (finding 3). Its tests are Contamination with basic lands and a filter-land control, and they could not see a card with two tap-alone abilities.
- **The 19-line fix (`f2a8872e96`)** is right for the activation it names, Capital City alone with Sol Ring [C by the fork's test]. It opens the floating-mana false positive (finding 2). Its test walks two plays and could not see a pick that floats unusable mana.
- **`x_above` (`4c7ab8764c`).** `tried[0]` now requires a value above the top to have been answered, which closes Neon's false positive [R]. A value above the top is tried only at boundHi+1, with the remaining answers drawn from the degenerate seeds.
- **I did not re-verify** `O-181`'s N9 and N10, `O-195`'s three new `drop` marks, or `O-192`'s three tests, beyond reading the diffs.
- **Point 13 (`db054f9009`) and points 12 and 15** were read, not tested. Point 15's chain from `par` to the nearest payment is right for a nested payment, since call ids are monotonic: my test's re-ask got new ids, 4 and 5 [C]. Point 12's variants have nothing to vary on the live pool, which has no face-down cards and no hidden choices; the record says so, and the fixture alone settles those lines.

## Misstatements (item 6)

| Where | Sentence | Correction |
|---|---|---|
| Record 12-21 08:06 | "An open option is judged on twice the seeds when the audit reads its cuts." | Only an open option with an X. The code reads `JUDGE_SEEDS * (cuts && above ? 2 : 1)`, and `above` requires `hasX`. Other open options get 8 seeds [R]. |
| Record 12-21 08:06 | "Three audits judged the bound … and none found a payable answer closed or cut." | Their judge takes the first answer of every menu of 2, 4, 8 or 16 answers at a play's first ask, on every seed. They did not judge the answers they are said to have judged [C]. |
| Record 12-21 10:05 | "The bar is the script's … with the judge's lines beside it: … no line is … `JUDGE_UNSOUND`" | The script's `--require` does not read the judge's counters, and the chain greps the lines into `faults-audit.txt` without testing them. The live run has 3 such lines already [R][C]. |
| Record 12-20 22:40 (N8) | "Such a payment failed whatever the order of its picks" | Not where one card has two tap-alone abilities that make different amounts (Eldrazi Temple) [C]. |
| Record 12-21 10:05 | "v2's controller answers `isAI()` false, so the seat takes the person's branch wherever the fork tests it." | Only outside `stock()`. Inside a heuristic answer the AI's controller is installed, and `isAI()` is true [R]. |
| `V2Judge` class doc | "seeded (a random answer of each ask …)" | The answers are random only across asks whose menu size is not a power of two [C]. |

## Against the earlier reviews (read after the above)

- **Astra (12-20 §2) said the judge shares source enumeration, activation and merges with the code it judges, and that it searches only eight seeds.** Both still hold. Neither Astra nor Neon found the correlation of the seeds, the report not reading the judge's lines, the lack of a denominator, or the unaudited bounds off priority.
- **Neon's `x_above` false positive is fixed.** Its "not independent of the code it judges" still holds.
- **Astra's "target retry exhaustion can still reach stock" (`V2Targets`)** I did not re-check, so I hold it open.
- **The N9 and N10 items Neon confirmed in the code** are said fixed in `12f2ab84f3`. I did not re-verify them.
- **Where I differ from the record:** the morning's 19 lines were an instrument defect, as it found. Its fix moved the defect to a different case rather than removing it (finding 2).

## Files

- `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-v6-fixes/V2OpusAuditPowerTest.java`: three tests, all passing (each passes where its claim holds).
- `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-v6-fixes/V2Pay-weaken.diff`: the weakened rule, behind `-Dopus.weaken=filter`.
- `scratch/Seeds.java`, `scratch/stats.py`, `scratch/live-stats.txt` and `scratch/ents.py`, in the same directory.
- The checkout `forge-v6b-opus` holds the test and the diff, uncommitted.
