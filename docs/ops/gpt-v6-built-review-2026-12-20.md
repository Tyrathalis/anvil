# GPT review, 2026-12-20 (20:26): interface version 6's fork part as built

**Doc status:** record · an independent review by GPT-6.3 Astra (through `codex exec` in a read-only sandbox: it ran read-only commands and wrote nothing), with the launching session's check of its findings on top. The user asked on 12-20, as the Python step began, that Astra and Neon review version 6's fork work so far. Astra's report follows unedited below the rule. Neon's review of the same work is [beside it](neon-v6-built-review-2026-12-20.md).

## How it ran

Astra ran from 20:11 to 20:26 (14 minutes, by the launching shell's clock) at Anvil `830dd16` and a read-only worktree of the fork at `4bc6730898`, the tip of `v2-v6` before this session's commits, exit 0. It read the two stores of version 5's fifth proof chain and ran no games, tests or builds. The brief, its log and the checkers' tests are in `data/runs/gpt-2026-12-20-v6-built/`.

## What was checked here

**Its verdict is to hold the proof chain,** and the checks agree. Two Opus checkers tested every claim against the fork at `4bc6730898`, one taking sections 1 to 3 and one sections 4 to 7 with the corrections table. Each wrote fork tests that fail where a claim holds. Their tables are `check-a.md` and `check-b.md` beside the brief. Checker A counted 26 claims and checker B 41 rows. Between them, 51 hold (18 reproduced by a failing test and 33 confirmed in the code), 8 hold in part, 6 are refuted, and 3 were not reproduced or not checked.

**The session's reading:** version 6 was built to keep wrong lessons out of the teacher's labels, and the build still writes some. Four closures make a payable play look impossible behind a label that says it is impossible: the colourless Reflecting Pool, a conversion of mana type the set check ignores, a faulted ask counted as an exhausted one, and Reunion of the House's running power check. A convoke set is recorded unlike the set the engine applied. An effect's cast is agreed to twice. v2's loop count misses two live callbacks, so a game can cap on one seat and not on the stock seat, and the outcome label then differs. The judge can write a `drop` mark over a real ask. None of these leaks hidden information, and every one has a fix of a few lines. Point 13, the aimed refusals after the ask is written, is not built.

### Findings that change what a network learns

| Astra's finding | Checked here | Route |
|---|---|---|
| Payment bounds lose payable answers: Prophetic Prism with improvise, a filter's restricted units, the colourless Pool, a conversion with improvise, a cast by an effect with improvise and kicker, floating colourless unobserved (§1) | **Holds.** Six of seven boards reproduced (1a to 1g); the Pool's (1d) and the conversion's (1e) closures carry `closed_exhausted`, a sound label on an unsound closure | Fork, before the proof chain (`O-197`) |
| A fault establishes no impossibility; an order-sensitive set is excluded sorted; the exclusion's identity omits `subj` (§3) | **Holds.** A faulted X on a payable Blaze gives `closed:exhausted` (3a); Reunion's refused order excludes the legal set (3b); a division's exclusion is shape only (3c) | Fork (`O-181`) |
| A convoke member that pays nothing is accepted (§5) | **Reproduced:** the answer names two creatures and the engine taps one | Fork (`O-195`) |
| An effect's cast is agreed to twice; retargeting, simultaneous triggers and failed resolution payments write no `drop`; priority's cut of optional costs has no `trunc` (§5) | **Holds.** The duplicate yes is reproduced; the rest are confirmed in the code | Fork (`O-195`) |
| v2's loop count misses `payManaCost` and `payCostToPreventEffect`; the header's `caps.loop` says 999 (§5, §6) | **Reproduced both ways:** a repeated prevention caps the stock seat at 256 and v2's never, and a prevention between numbers caps v2's alone | Fork (`O-188`) |
| The judge writes `drop` and shares the side table and the loop count; `x_above` fires where no value above was tried (§2) | **Holds** (2a and 2c reproduced) | Fork (`O-187`) |
| An anonymous copy of a face-down creature shows no type; a ward ask names no host the seat cannot identify; O-196's empty lists (§4) | **Holds as losses, not leaks.** No test made a face leak (4a's timing road is open only for a face-down cast with no ask between) | Fork (`O-190`, `O-196`) |
| Point 13 is not built (§7) | **Holds** | Fork (`O-192`) |

### Findings about the tests and the record

- **Tests that cannot fail.** `V2RefusalTest`'s random-stream test draws from no stream, and `V2LoopTest` passes when the outcome is null. `V2FaceDownTest` strips every name before it compares, so it cannot catch a name in an event. These are routed with the instruments (`O-192`).
- **The record's overclaims.** "That closure is sound" (the four closures above), "the twin offers the same menus" (the live play and the judge mark different abilities), "writes and counts nothing", "colourless included", "one helper … six places", "`pt` for every creature", "fourteen unreached" (eleven), and "as in the stock seat" for the prepared hooks. The record is not rewritten; the entry of 12-20 that files this review corrects them, and `v2-interface.md` describes the build as it now stands.

### Findings that do not hold

- **Refuted:** integer masks overflowing (it needs 31 or more optional costs), the window stamp ignoring life (an undo restores the random stream before reuse), a payment needing a checkpoint (deterministic under the restoring undo), the proof consuming the first matching option (first in, first out matches the attempt order), the trip surviving restoration (`setGameOver` is not undone), and name menus reading hidden cards (only Alhammarret, which reveals first).
- **Not reproduced:** the undo twin failing on a command-zone cast (the asymmetry is real and cheap to remove).

---

# Verdict — hold the proof chain

**The fork should not enter its acceptance proof as built.** [C] It can exclude payable plays, learn from abandoned answers, and alter the frame while judging its own closures. The undo proof does not yet establish that its two arms offer the same menus. Point 13 is still unbuilt, as is the subsequently agreed O-196 work.

I would fix the payment bounds and judge isolation first, then refusal identity and restoration, face-down knowledge, attempt accounting, and loop equivalence. Complete the contract against the corrected writer before spending the 240-game proof.

I reviewed Anvil at `830dd16` and the ten-commit, 32-file fork change through `4bc6730898`. I streamed the two specified v5 stores. I did not run games, tests or builds, or consult the earlier reviews.

**[R]** Read directly from code or records. **[C]** Recomputed or derived from code, including constructed boards. **[I]** Inference requiring an execution witness. Java references below use class names and line numbers at the reviewed fork commit.

## 1. Payable answers disappear

These are the first regression boards I would add. The card scripts are present in this Forge checkout.

| Board | Legal completion and erroneous cut |
|---|---|
| **Whir of Invention, three Islands, Prophetic Prism** | [C] X=1. Tap the Prism for improvise and pay UUU. Its mana ability costs one and makes one. `V2Check:1176–77,1205–15,1256–66` counts zero net mana for it, then merges its improvise unit into its nonempty production list without increasing `reach`. Reach remains three. `V2Controller:1244–55` gives X a top of zero. |
| **Stonecoil Serpent, untapped Wizard’s Rockets and nonsick Pit Automaton** | [C] Activate the Automaton for two mana restricted to activated abilities. Pay Rockets’ X=2 and cast Serpent for two. `V2Check:1120–38,1156–77,1282–96` discards the restricted units from the spell’s usable supply. It uses them to discount fixed activation costs, but Rockets only adds colours to surviving units. There are none. X=2 disappears. |
| **Lightning Bolt, Rosheen Meanderer and Wizard’s Rockets** | [C] Rosheen pays Rockets’ X=1, which makes red. The same defect can close the entire spell or end its payment before offering the source. `AbilityManaPart:405–18`, `V2Pay:276–324`. |
| **Sol Ring, untapped Reflecting Pool, tapped Wastes** | [C] The Pool can make C. Forge’s mana-ability test admits it. `V2Pay:538–51` converts reflected types through `MagicColor.fromName`, then tests `reflect & MagicColor.COLORLESS`. That constant is zero. `reflect_none` closes the sole source, and the resulting forced failure can become `closed_exhausted`. |
| **Whir exiled by Gonti, Lord of Luxury, three Mountains, Ornithopter** | [C] X=1. Improvise with Ornithopter and spend three red as blue. The listing leaves conversion open, but the set calculation loses it. `PlaySpellAbility:476,506,649`, `V2Pay:602–13,696–705,781`, `V2Check:1327–49`. The set can be refused as `set_none` before the converted payment. |
| **Into the Roil cast by an effect, two Islands, Inspiring Statuary and Spellbook, a legal target** | [C] Pay kicker by improvising both generic mana. `V2Controller:1028,1573–87` tests the unadjusted cost without the stack-granted improvise. The board recognises `stackGrant` separately from `reducers` (`V2Check:244–55`). The kicked option disappears. |

[C] Floating colourless is also missing from observations. `V2Snap:81–84` looks up `MagicColor.WUBRGC`’s zero, whereas `AbilityManaPart:198–205` produces `ManaAtom.COLORLESS` and `ManaPool:58–74` indexes that byte. This is inherited, and matters directly to the new payment supervision.

[R] The remaining O-168 guards are absent. Sources are tested for playability now (`V2Check:279`), target candidates are counted before the actual move to stack (`:894–908,1708`), and test-mode adjustment still chooses reductions in one order (`CostAdjustment:243`). The direct X-parameter scan at `V2Check:1660–73` cannot establish independence through arbitrary script variables.

[R] Delve gets a count range, with no stranding re-ask and sometimes no `need` (`V2Pay:850–903`). Unmarked convoke/improvise/waterbend explicitly accepts a stranding set (`:642–43`).

## 2. The judge can corrupt the evidence it collects

**[C] A judged activation can drop a real decision.** `V2Asks:110–23` bypasses writing, leaving the judged payment’s `call` at −1. `V2Pay:414–15,439–43` nevertheless reads the frame’s last ask and writes `drop` on activation failure. `V2Frame:585–608` has no judge guard. After any earlier real ask, a judged `reflect_none` or refused Rockets activation can mark that earlier position abandoned.

[R] The judge also shares Census, the ability side table, direct counters and snapshot/knowledge machinery. `V2Frame:968–994` registers abilities and increments `face_key` directly. Its saved tracker does not save the whole writer. Suppressing bus events and ordinary `count()` calls is insufficient.

**[C] `x_above` can mean no above-bound X was tried.** `V2Controller:860–72` falls back to a seeded answer when the bound is unread or its successor exceeds the judged menu, then calls *any* successful play `x_above`. The judged range is itself cut at 99 (`V2Asks:600–10`). The hundred-mana board in `V2BoundTest:522–545` supplies an immediate witness. The test injects 100 directly, bypassing menu validation.

[R] The audit tries at most 32 nonland options per sampled listing by default, with eight seeds, after merging and a heuristic trial. It does not independently enumerate missing variants, source cuts, set members, or excluded prefixes. The walk limits numbers to 13, permutations to 720, subsets to 4,096 and repeating sets to homogeneous selections (`V2Judge:66–87,141–203`).

[C] It is partly independent of heuristic payment, but shares the source enumeration, colour handling, activation procedure and merge decisions it judges. Both arms fail the colourless Pool case. Target retry exhaustion can still reach stock (`V2Targets:59–61,299–302`). A failed search is inconclusive.

## 3. A refusal does not establish the prefix it excludes

| Path | Finding |
|---|---|
| X and forced answers | [C] The Blaze fault fixture (`V2PayTest:461–82`) has three Mountains. A cancelled first X records no model choice. `V2Asks:305`, `V2Excl:134–43` can exhaust this payable option immediately. Exceptions also enter the refusal path (`V2Controller:591–605`). Neither establishes impossibility. |
| Sets and targets | [C] **Reunion of the House**, with Craw Wurm (6), Shivan Dragon (5), Char-Rumbler (−1) in the graveyard. The order 6,5,−1 fails the running power check at 11. −1,6,5 succeeds at 10. `V2Targets:251–65,330–35` consumes pick order. `V2Ask:176–81,274–301` sorts the exclusion, wrongly closing the legal last pick, or the stop with a fourth candidate. |
| Division, modes and other menus | [C] `V2Excl:74–76` matches shape and positions, omitting option identities, `rep`, subject, host, question, parent and need. Reversing the same target set changes the first division recipient (`V2Targets:395–431`), yet matches the earlier prefix. The same structural weakness applies to changed mode and cost menus. |
| Payment | [R] There is no payment-specific choice checkpoint. `V2Pay:387–94` returns failure and `V2Excl.fail()` takes the last model choice anywhere, including an inner X, colour, abandoned activation or earlier redo. An immediate dead end has no source ask. Blindly backing up to the source would also be unsound where another inner choice works. |
| Re-asks | [C] `walked()` records every attempt into every enclosing scope. It never removes superseded answers. When the union of scopes excludes everything, `V2Asks:280–83` clears `out` instead of propagating exhaustion. The stock fallback at `:200–26` does not check the exclusion before applying its answer. |
| Window | [C] Pass and commit clear correctly. The reuse stamp (`V2Controller:343–49,389–408`) ignores life, mana, taps, control and stack contents. A same-size state change can preserve stale exclusions. An unrelated draw or log entry can erase them. `V2Excl.drop()` clears prefixes but retains the refusal count. |

**[C] The undo twin is not equivalent.** The judge explicitly roots `opt.way.base` in its mark (`V2Controller:898`). Live play and the preceding heuristic trial still use `mark(g)` (`:542,798`). `PlaySpellAbility:629` replaces the ability’s host. `V2Opt:567–93` shares bases across variants. An injected refusal after a command-zone cast can therefore leave an external ability changed in the played arm only. [I] Retrying Fireball from that listing is the direct witness to run.

[R] `ForkUndoMeasure:1298–1319` consumes the first matching option at a fresh ask. Replay transmits the final prefix, without mismatch resets or controller state. `mark_failed` truncates the original while empty replay exhausts the twin. Census state is outside the game memento too.

## 4. Face-down privacy remains unproved

[R] The normal stack, event, option, trait, cause and ask-key paths call `akField`. The public stack entry and private nested face are a useful separation. **The helper is not universal, and its inputs are not necessarily current.**

| Road | Remaining exposure or loss |
|---|---|
| Stack and events | [C] `V2Bus:260` freezes the key and visibility before queued knowledge changes are resolved. `V2Frame:925–30` resolves the card reference later. A previously known hand card cast face down can therefore combine old key visibility with new tracking. [I] Exercise a revealed morph cast without an intervening payment snapshot. `V2Bus:264` also has a direct raw-key fallback when the view lacks a host. Its normal reachability is unproved. |
| Options, traits, causes, subject | [C] Private `face` participates in identity, merging, occurrence numbering and cause sorting (`V2Opt:129,181,284,326–54`, `V2Asks:816–26`). Redacting afterward cannot undo differences in count or ordering. Ability causes append bare `e` without `see` or `sg` (`V2Opt:301–11`). `V2Frame:455` omits even a pointable public host if its identity is unknown. |
| Raw fields | [R] Actual canonical text, host and key remain in `abil`, names in entities, labels and event strings in their respective records. `occ.face`, optional costs and distinguishing `occ.cost` have independent paths. These require explicit projection rules. Raw presence alone does not establish an encoded leak. |
| Copies | [C] `V2Know:288–92` handles an already anonymous face-up copy. `K.name` is cached on first encounter (`:362`) and reused in references and knowledge accounting. A later change of copy state is not reflected there. Anonymous face-up copies also miss `faceDown()`’s keyword/type writer. |
| Exile | [C] `V2Know:416,478–91` relies on an earlier exile snapshot and a resolving top-level Play chain. `PlayEffect:251–53,316–17,369–70,391–93` has exits after turning up without restoring. `poll()` can subsequently grant everyone knowledge. `faceKnown()` also omits the controlled-player exception in `CardView:719–24`. |
| Mixing, counts and timing | [I] `V2Know:498–509,725` recognises a narrow resolving-chain pattern. Other shuffle paths, persistent raw IDs, ordered events, alias reassignment, option multiplicity, private ask timing and `rest`/library counts need paired witnesses. Rewriting a key alone cannot certify them. |

[C] Both `pc-033` and `pc-117` contain Hooded Hydra with morph and neither appears in the holdout list.

[R] O-196 remains design. Require explicit empty colour and keyword overrides when the last characteristic disappears. `V2Snap:370–82` currently omits empty lists. Define the reference face for transformed and copied cards and keep private-zone changes private. Current `pt` covers battlefield creatures and face-down stack creatures (`:295–301`).

## 5. Attempts, new asks, loops and flags

[C] **A committed action can retain an unapplied convoke pick.** Chord of Calling at X=1, three Forests, two red creatures and a green creature. Each red creature can individually pay the generic part. Choose both reds. The second pays nothing and is silently skipped, the Forests finish payment. `V2Pay:638–71,767–816` accepts this because the stranding test allows nonpaying members. The recorded set differs from the applied set.

[R] Further uncovered attempts include failed optional retargeting (`V2Targets:75–92`), simultaneous trigger plays whose result is ignored (`V2Controller:1526`), and accepted resolution payments that fail (`:1607–11`).

[C] Effect-cast confirmation is linked by `confirmedAt == asks.puts`, without identifying the effect or card. A split-card choice between confirmation and casting creates another yes and leaves the earlier attempt outside `drop`. An unrelated preceding yes can suppress confirmation or be dropped itself. `PlayEffect:260,327,464`, `V2Controller:1555–63,1704–06`.

[R] Optional costs retain none and enumerate ordinary combinations. Priority’s over-four cut is counted without `trunc` (`V2Opt:575–79`, `V2Controller:424–32`). Effect casts mark it, subject to the incorrect affordability filter above. Both use overflowing integer masks. Opening-variant handling precedes the probe check (`V2Controller:989,1011`).

[R] The live name fallback reads only the menu. Predicate menus use the supplied pool or the entire database. Explicit lists retain supplied order, correctly following the naming section. Their provenance still depends on the engine (`ChooseCardNameEffect:64–124`). Pile-one and both-down handling agrees with `TwoPilesEffect:96–111`.

[C] Census shares the stock scalar key and per-game 256 default, but misses live `payManaCost` and `payCostToPreventEffect` entries (`V2Controller:1136,1615`, versus `PaymentTelemetry:84`, `ChoiceDirective:247`). A repeated already-paid prevention callback demonstrates the difference. `Census:183` also classifies listing probes and judge plays as heuristic probes. Its trip and writer shutdown survive game restoration.

[R] **Flags off:** I found no new direct game-RNG draw on the ordinary stock path. `CostAdjustment:180` defaults to normal behaviour. **Recorded:** `V2Recorder:62` changes superclass to `CensusPlayerController`, adding the tripwire and inherited hooks, including earlier delayed reveal at `CensusPlayerController:613–18`. Its extra listing at `V2Recorder:103` can itself contribute callbacks. [I] Exact game and stream parity requires the barred comparison.

## 6. Contract delta at the reviewed commit

[R] `V2Frame:47–52` still declares schema/interface 5 and the old catalogue hash.

| Record | Required additions or changed semantics |
|---|---|
| `dec` | `out` as numbers or arrays of picks, including singleton arrays and sorted sets. `trunc.why` = `span`, `x:room`, `x:<open reason>`, `announce:<variable>`, `optional_costs`, `closed_whole`. `trunc.closed` contains complete options. `V2Frame:481–504`. Remap exclusions through reader option sorting. |
| `mark` | Undo `fail` and `closed` = `exhausted`/`whole`. Refusal reasons include `set_none`, `set_strands`. New `drop` with `s,t,p,call,from,why`, allowing call −1. Reasons `activation_refused`, `reflect_none`, `play_refused`, `trigger_refused`, `cast_refused`. `V2Frame:597–608,745–71`. |
| Faults | `ret.why=exhausted`, `redo.why=fault:exhausted`, corresponding `end.faults` reason. Permit cancelled announcements without `ans.num`. `V2Asks:1580,1687`, `V2Targets:290–93`. |
| Identity | Nested `face:{ak,see}` alongside public `ak` on stack, events/references, options, traits, causes and decisions. Distinguish existing `occ.face` string. Register canonical `H:\nFaceDown`, side-table kind `face_down`. `V2Frame:960–994`. |
| Entities and options | Public `pt`, new `ty,col,kw` arrays. Piles use `sp=pile`, `sy=pile1/pile2`, `f.cards:[{e}]` or `f.n` including zero and one, conflicting with v5’s source multiplicity minimum of two. `V2Snap:295–301`, `V2Asks:1281–94`. |
| Catalogue | Replace removed `chooseOptionalCosts` with one ability variant and `occ.opt`. Clarify existing name, pile, splice, static, reduction and payment-set rows, including `need` and fallback. `orderCosts` remains a procedure. |
| End | `loop:probe:<method>` and `loop:<method>`, possibly incomplete final invocation. Existing `end.loop` carries callback/streak. `game.caps.loop` still says 999 (`V2Frame:257`). New open counters include exclusion, truncation, bound, judge, drop, naming, `face_key`, `fd_play_window`, `know_lost_mixed` and after-cap families. |

## 7. What the tests and record establish

| Points | Test coverage and missing witness [R] |
|---|---|
| 1 | `V2RefusalTest` covers numeric holes, synthetic masks, propagation, Serpent retries, clearing, combat and improvise. **The random-stream assertion cannot fail for an RNG regression** (`:94–104`), since it draws nothing. `:155` manually calls the remaining forced answer a choice. No actual refused convoke replay or full twin-menu comparison. |
| 2, 3, 6, 14 | `V2BoundTest` checks selected numeric ranges, named boards and Whir subsets. `pays()` exits on first success, `asked()` follows one continuation. `:208–225` checks Blaze and selected counters only. `V2CheckTest` and `V2PayTest` cover individual fixes. Missing cross-effects above, waterbend, O-168 guards and exhaustive continuation agreement. |
| 4 | `V2FaceDownTest:86–95` compares events only after deleting names and messages. The key test counts matches, without requiring each road. No complete paired trigger/copy/exile/mix/reveal encoding comparison, positive characteristic sensitivity or O-196 scenarios. |
| 5, 8 | `V2EffectCastTest` exercises direct cast calls and synthetic optional lists. North Star and reduction are direct callback calls (`:158–78`). `V2NamePileTest` checks supplied menus and fallback. Missing full effect/probe separation and hidden-world pairs. |
| 7 | `V2LoopTest` exercises the threshold and selected streaks. `:74–75` substitutes Draw when the outcome is null. It cannot establish outcome classification, all callback parity or restoration. |
| 10 | `V2AttemptTest` covers a faulted Rockets activation, ordinary payment and refused direct cast. Missing nested successful actions, partial sets, unrelated confirmations, simultaneous triggers and judged drops. |
| 9, 11–13, 15–16 | Contract, projection, swap and training checks remain cross-language work. **Point 13’s fork requirement is absent.** `V2Asks:171–74` injects before writing, and `V2Controller:1103` before deciding the cost. No after-answer 50-action witness. `endVoid:338–49` relies on a game reason that undo can restore. |

[C] I independently counted 240 games per supplied store, 17,136 served model priority answers and 4,141 undone. Served game 31 has Rockets at 310 and X=68 at 311 inside committed action 104. Hidden library entities total 58,050 served and 46,737 recorded. Both game 98s ended in wins. These are v5 baselines only. The reported 236-test result and mutation runs remain unverified.

### Corrections to the design and running record

| Quoted statement | Correction |
|---|---|
| “That closure is sound” | [C] Faults, exceptions, order-sensitive sets and the Pool counterexample defeat it. |
| “the twin offers the same menus” | [C] Replay lacks restoration and mismatch-state equivalence. |
| “every bound off and every answer walked or seeded, under a mark, and writes and counts nothing” | [C] The judge retains cuts, shares payment logic and can write `drop`. |
| “`V2BoundTest` enumerates Astra’s boards whole with it.” | [R] Bounded existential searches and selected menu comparisons. |
| “colourless included” | [C] The reflected colourless branch is unreachable. |
| “One helper does it at all six places a key is written” | [R] Six normal paths, a raw event fallback, an independent side table and visibility timing dependencies. |
| “Power and toughness are written for every creature already.” | [R] Restricted to the cases at `V2Snap:295–301`. |
| “The fourteen unreached callbacks of `O-185` stay behind the wire proof’s `stock:` line.” | [C] Eleven of that named fourteen remain after splice, reduction and optional static were implemented. |
| “`preparedTrigger`, `preparedCopy` and the `chooseNumber` overload with parameters carry no loop count” | [R] The prepared hooks can count synthetic target callbacks at `CensusPlayerController:239,271`. The parameter overload lacks its own entry. |
| “The undo point’s aimed refusals land after the ask is written” | [R] Both relevant injection paths still precede it. |

**Recommendation [I]** — retain the existing bar. Add the counterexample boards, byte-level judge isolation, exact replay-menu comparison, and paired visibility witnesses as prerequisites. A clean aggregate proof with the current judge would leave several of the most expensive errors undetected.