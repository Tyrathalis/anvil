# GPT review, 2026-12-21 (10:43): interface version 6 since the 12-20 reviews, and the audit of its payment bounds

**Doc status:** record · an independent review by GPT-6.3 Astra (through `codex exec` in a read-only sandbox: it ran read-only commands and wrote nothing), with the launching session's check of its findings on top. The user asked for it on 12-21, while the deeper audit of `O-197` ran. Astra's report follows unedited below the rule.

## How it ran

Astra ran from 10:25 to 10:43 (18 minutes, by the launching shell's clock) at Anvil `f74b9aa` and a detached worktree of the fork at `f2a8872e96`, exit 0. It read the morning's audit and the first 155 games of the live one, and ran no games, tests or builds. The brief left out point 13 and the transport code. The brief, its log and the checker's tests are in `data/runs/gpt-2026-12-21-v6-fixes/`.

The three reviews of 12-21 had one brief in three wordings: the fixes to the 12-20 findings, the four points built last, the payment bounds, the audit as an instrument, how the seat is told apart, and misstatements. The other two are [Neon's](neon-v6-fixes-review-2026-12-21.md) and [Opus's](opus-v6-fixes-review-2026-12-21.md). Two Opus checkers tested the claims on boards in fork tests of their own; their tables are `check-a.md` (Astra's and Opus's board claims and the audit's three lines) and `check-b.md` (Neon's claims) beside the briefs.

## What was checked here

**Its verdict is to hold the proof chain, and the checks agree.** Of its six boards, five reproduce and one is refuted. Its reading of the audit's three lines as the instrument's holds on the boards.

| Astra's finding | Checked here | Route |
|---|---|---|
| Forsaken Monument, Wastes and Mind Stone: a wrong colour pick is called short and exhausts a payable spell (§1) | **Reproduced** (A1): `pay_short` and `closed_exhausted`, and the {C} pick pays. The cards are in the live pool | Fork (`O-181`, `O-197`) |
| Phyrexian Tower turns Lys Alana Dignitary on inside a payment (§1) | **Reproduced** (A2): Garruk is closed `pay:count` and the walk pays; Stonecoil Serpent is offered X to 10 and 12 is paid. It contradicts the record's scan of 08:06 | Fork (`O-168`, `O-197`) |
| A multicolour creature cannot pay generic by convoke (§1) | **Refuted** (A3): the set is open and the cast stands; an empty colour intersection iterates as colourless | None |
| A convoke member answered colourless pays nothing and stands unmarked (§1) | **Reproduced** (A4), March of the Multitudes with Qasali Pridemage | Fork (`O-195`) |
| Island and Reflecting Pool leave Warping Wail open where nothing pays {C} (§1) | **Reproduced** (A5). A wrong answer left open, not a payable one closed | Fork (`O-197`) |
| Kinnan with Wizard's Rockets (§1, marked as worth testing) | **Reproduced** (A6): Grizzly Bears is closed and the walk pays | Fork (`O-197`) |
| A refused Miracle cast leaves its yes in the decision record (§2) | **Reproduced from the live frame** (A7), game 16, ask 81. No fork test | Fork and Python (`O-193`, `O-195`) |
| A redo at an unmarked dead end drops picks that stayed spent and keeps their child asks (§2) | **Reproduced in the reader, both ways** (A8). No board was found where the heuristic then finishes the payment | Python (`O-193`) |
| The convoke colour asks and delve carry no remaining cost (§2) | **Reproduced** by the second checker (N11) | Fork (`O-189`) |
| The report passes the judge's lines; the judge's seeds take the first answer; no count of cuts tried (§3) | **Holds.** The script's rule was read here, the run printed PASSED over three lines, and Opus recomputed the seeds independently | Instrument (`O-201`) |
| The three live lines are the instrument's (§3) | **Holds on the boards** (J1) | Instrument (`O-201`) |
| The audit's games reach few boards with many sources (§3, its table) | Not recomputed here; Neon's counts from the same frames agree in kind | Instrument (`O-201`) |
| `stock()` installs the AI's controller, so `isAI()` is true inside a heuristic answer (§5, corrections) | **Read here and holds**; the record's 10:05 sentence is corrected at 11:40 | Record |
| The other corrections of §6 | Read, not each tested; routed with the document pass | `O-205` |

---

# Verdict — hold the proof chain

**[C] The branch at `f2a8872e96` still removes payable answers, and the Python decision record still contains an answer to a refused cast. The live audit has already reported three `JUDGE_UNSOUND` results that its reporting script would allow through.**

[I] Before running the expensive chain, fix the payment and exclusion counterexamples below, establish the boundaries of failed attempts, and repair the audit's verdict and coverage accounting. Add the counterexamples as independent witnesses. Keep the previously agreed deferral of controlled players, O-199.

[R] I reviewed the detached fork, Anvil at `f74b9aa`, the card scripts and the two authorized runs. I ran no games, builds or tests and made no filesystem changes. The live figures below are a snapshot of **155 indexed games**, not a prediction of the completed run.

[R] denotes source or frame evidence, [C] a recomputation or deduction from it, and [I] a conclusion requiring an execution witness.

## 1. Payable answers still disappear

| Finding | Board and derivation |
|---|---|
| **[C] O-181. A single bad source choice can exhaust a payable spell.** | Forsaken Monument, untapped Wastes, an opponent's Urborg, Tomb of Yawgmoth, and Mind Stone in hand. No other available mana. Wastes can tap for B or C. The Monument adds C only to the latter. `V2Check:308–318` deliberately ignores the trigger's `Produced` condition, counting two units for either activation. Both therefore survive the source test. Choose B. One generic remains, all sources are tapped, and both abilities cost a tap alone. `V2Pay:388–408,439–444` calls `blameBefore`. `V2Excl:172–192` finds no earlier choice and exhausts Mind Stone. Choosing C would pay it. **All these cards occur in the live pool.** `dc-865068` itself holds the Monument, Wastes and Mind Stone. |
| **[C] O-168/O-197. A mana ability can enable another during payment.** | Empty graveyard, nonsick Lys Alana Dignitary, Elvish Visionary and untapped Phyrexian Tower. Cast Garruk Wildspeaker, `{2}{G}{G}`. Sacrifice Visionary to Tower for BB. Dignitary can now tap for GG. Its script checks `Count$ValidGraveyard Elf.YouOwn`; the default comparison is GE1. `V2Check:282` omitted it before the sacrifice and `:808` classifies sacrifice as lowering. Forge rechecks eligibility at `SpellAbility:350`. The listing reaches two instead of four. With Stonecoil Serpent and eight additional Forests the same error cuts X=12 to 10. Dignitary is outside both current pools. |
| **[C] O-195/O-197. A multicolour creature cannot pay generic through the seat's convoke implementation.** | Chord of Calling at X=1, three Forests and Baleful Strix. Strix pays the generic, Forests pay GGG. `V2Pay.completes:898–930` permits colour zero after intersecting UB with G. Forge accepts zero for generic (`ManaCostBeingPaid:487`, `ManaCostShard:329`). But `everyMemberPays:775–793` iterates the empty intersection and returns false. The set is refused. The same defect affects Conclave Tribunal, three Plains and Strix, all precon names. **The judge runs this rejection too.** |
| **[C] The converse of that convoke defect remains.** | March of the Multitudes at X=0, Qasali Pridemage and enough lands to pay GWW. The preliminary test finds a coloured payment. The subsequent `chooseColorAllowColorless` offers zero as well (`V2Asks:878–893`). Zero pays nothing. `V2Pay:754–765` skips the creature and the lands can finish. The recorded set and colour can stand without the tap. Also, `everyMemberPays` recurses with `artifacts=false` after the first improvise/waterbend member. |
| **[C] A wrong answer left open.** | Island and Reflecting Pool alone, Warping Wail's token mode. `V2Check:765` assigns reflected mana `ALL`, so `{1}{C}` passes. Both lands actually produce only U. `V2Pay:595–609` cannot manufacture C. Every completion fails. `V2BoundClaimsTest:69` supplies a **tapped Wastes**, which changes precisely this result. |
| **[I] Another undercount worth testing immediately.** | Kinnan, Bonder Prodigy, Wizard's Rockets and one Forest. Rockets at X=1 should give the chosen unit and Kinnan's reflected extra unit. `V2Check:287,308,1309` separates X filters from the sources receiving tap-trigger extras. Verify Forge's trigger on the sacrificed Rockets with registered triggers. The X-filter tests do not exercise this combination. |

[I] The first fix should remove the inference from *tap-only* to *equal yield*. The second needs a conservative guard for changing activation conditions. The third needs one shared specification of legal keyword payments, checked independently against Forge's application of the chosen set.

## 2. A failed cast reached the training record

**[C] Live game 16, `inv-0003`, turn 4, draw step, Temporal Mastery.** I reproduced the following through `store.read_seat` on its indexed frame.

| Ask | Answer and result |
|---|---|
| 80 | Forced selection of Temporal Mastery |
| 81 | `confirmAction`, model yes, `decision=True`, `unstood=None` |
| 82 | `playSaFromPlayEffect`, model yes, `unstood=drop:cast_refused` |

[R] Events 502–504 move the card onto the stack and back to hand. The drop starts at 82. The Miracle trigger resolves.

[C] `PlayEffect:260,464` obtains both answers. `V2Controller:1662–1674,1826–1831` recognizes the earlier agreement through an API and root-object comparison that fails here. `sources.py:133–156` retains 81 as an ordinary model decision. The earlier decision to reveal the Miracle is separate and should survive.

[I] Give the cast attempt an explicit identity and starting position, including selection and confirmation, and close it on every exit. The Mosswort Bridge split-card test and the direct refusal test do not exercise Miracle.

### Other boundaries of points 15 and 16

| Finding | Evidence |
|---|---|
| **[C] Standing answers can be discarded.** | At an unmarked payment dead end, `V2Pay:445–455` explicitly keeps what was paid, writes `redo` for the payment, then lets stock finish. `store.py:231–250` removes the entire call, including successful earlier sources. It does not recursively remove child calls. A successful stock completion would therefore lose standing sources while retaining their subordinate choices. [R] The five live `pay_rest_stock` cases I inspected failed, so those games do not establish the successful case. |
| **[R] Marks cover only their specified seat and range.** | `V2Frame:510` associates an action with its owner's asks. `SeatReader` matches same-seat act, call or sequence interval. `WrappedAbility:431` can confirm before `playSpellAbilityNoStack` starts its drop range. The recorder infers rollback from newly failed AI memory (`V2Recorder:202–225`), and lacks equivalent general attempt tracking. [C] I found no opposite-seat decision inside an undone or rolled-back action in the sampled frames. |
| **[C] The ordinary nested payment chain works.** | Live g38, asks 286–289. Outer cost 2, inner cost 1 with `paying=[2]`, then the colour choice sees the outer 2, then the outer cost is 1. `store.py:258–269` follows the recorded parents correctly. |
| **[C] A payment's latest recorded need can be stale or absent.** | The convoke set call ends before the colour loop (`V2Pay:694–754`). Those colour asks have no continuing set call giving the evolving remainder. `atDelve == null` also leaves delve without `need`. The synthetic nested-payment test supplies the missing links itself. |
| **[R] Provenance is useful but narrower than the claim.** | `game_record` counts fault and choice rows before filtering, including refused choices. Its fallback share cannot count unwritten heuristic work. The fixture mutation checks the supplied marks and selected answer forms. It cannot discover a missing mark like g16, nor establish invariance of every downstream training target. |

## 3. The audit would pass evidence against its own bar

### Three live alarms

| Indexed game | Finding |
|---|---|
| **[R] 38, `inv-0007`, turn 12** | Insidious Fungus, cut Talon Gates of Madara, recorded need `{2}{G}{G}`. That is Castle Garenbrig's activation inside the Fungus payment. |
| **[C/I] 38, interpretation** | The untapped board at ask 284 has Castle, Gates, Shifting Woodland, Cabaretti Courtyard and Fungus. Once Castle taps, its four-mana activation cannot finish. An inner choice can move that payment, its enclosing activation fail, and the outer action stand another way. `V2Judge.CUT` retains the first cut across that failure. This is a likely false positive. The judge emits no path with which to settle it exactly. |
| **[R] 82, `inv-0016`, turn 14, both main phases** | Arcum's Astrolabe, cut Seat of Synod for U and Darksteel Citadel for C, each with `{S}` remaining. Snow-Covered Island is available. |
| **[C] 82, interpretation** | The nonsnow unit can remain floating while the Island pays the snow cost (`ManaPool:209–261`). The accepted action meets the literal completion rule. `V2PayTest.aPlainLandIsNotOfferedForASnowPart` requires suppressing that tap. The project needs to resolve this disagreement between the stated rule and the intended menu. Neither alarm means nonsnow mana paid `{S}`. |

**[C] `scripts/b1_check_read.py sum --require` would miss all three.** Its `PREFIXES` omits `judge`. Lines 117–157 fail on heuristic closed-and-stood outcomes, recorded shut picks that stood, out-of-range keyword counts, `undo_void` causes or zero games. It never reads the judge verdicts. The shell's grep copies diagnostics without making them failures. Printing is itself limited to 60 unsound lines.

[R] Missing ends, ordinary crashes, absent audit coverage and duplicate game indices are not independent failure conditions. The driver also gives `rec-nowriter` a tripwire of 100,000,000, contrary to the v6 bar's default in both arms.

### Why even a repaired report can miss a wrong closure

| Gap | What a pass can miss |
|---|---|
| **[R] Shared implementation** | The judge uses the same listing, source eligibility, merging, cast procedure, cost decisions and target machinery. `everyMemberPays` still rejects sets. Reflected colour narrowing still runs. `payable()` returns true under the free judge without registering its suppressed answers. Resolution-time payments are outside the priority cast trial. |
| **[C] Seed coverage** | `V2Controller:926–968`, `V2Judge:100–130`. Recomputing Java's random stream, **all eight seeds choose index zero on the first nonforced binary, four-, eight- or sixteen-option one-pick ask**. For a first 13-value number ask the offsets are 8, 6, 6, 7, 7, 4, 4, 5. Some simple alternative continuations have zero coverage. |
| **[R] X and enumeration** | Only open options with X in the base mana cost get the doubled schedule. Above-bound trials require a qualifying ask within its range. Ordinary numbers sample at most 13 values. `Walk` caps permutations at 720, subsets at 4,096 and explores homogeneous repetitions. Tests also override some answers. |
| **[C] “Moved” is neither acceptance nor persistence.** | `V2Pay:478–509` compares unpaid shard count and total floating mana. The first off-colour unit on `{2/B}` replaces one shard with one generic (`ManaCostBeingPaid:529`), moving neither count. A same-size filter exchange can change usable colours. Conversely, a subsequently abandoned nested payment can satisfy the predicate. |
| **[R] Sampling** | `V2Controller:446,764–849` skips retries, samples fresh priority listings, assumes land success and tries the first capped nonlands. A capped ask contributes option counters before returning without `audit_asks`. A counted ask can contain `nomark`, `stop` or `threw`. The heuristic cannot witness a targeting, ordering, sacrifice or payment plan it never selects. Its `trial` also lacks the judge's explicit census restoration. |
| **[R] Controls** | `V2BoundClaimsTest:220–259` requires a cut, a standing play and no cut result equal to `stood`. A thrown or stopped cut play satisfies the last check. There is no denominator of distinct cuts actually attempted, by kind, in the game counters. |

[I] Require complete per-option verdicts, count unknowns separately, retain the nested payment path and its final disposition, and target the removed answers explicitly. Use a separate Forge-level witness for the shared guards.

### What the games actually cover

[C] I streamed indexed games individually, reconstructed fresh priority ordinals and matched their sampled counts to the end counters. Morning figures exclude the incomplete first copy of g41. Live figures cover indices 0–167 except 8, 9, 141–144, 148–149, 153–154 and 157–159.

| [C] Measure | Morning | Live snapshot |
|---|---:|---:|
| Complete frames / distinct deck pairs | 48 / 10 | 155 / 155 |
| Median / maximum ending turn | 13 / 26 | 18 / 46 |
| Audited asks | 12,494 | 17,501 |
| Turns 1–13 / 14–26 | 10,918 / 1,576 | 10,937 / 5,957 |
| Turns 27–39 / 40+ | 0 / 0 | 552 / 55 |
| Pass-only asks | 9,480 | 13,837 |
| Non-pass asks with ≥5 / ≥10 source candidates | 106 / 0 | 288 / 3 |
| Maximum source candidates | 9 | 12 |
| Filter and reflected source together | 0 | 6 |
| Closed count / colour verdicts, all refused | 16,449 / 1,397 | 19,189 / 1,485 |
| Closed target / mode verdicts, all refused | 10,449 / 649 | 11,605 / 534 |
| Open non-X stood / refused / cut | 2,401 / 1,620 / 0 | 3,489 / 1,636 / 3 |
| Open X stood / refused | 5 / 131 | 22 / 98 |
| Actual model convoke/improvise/waterbend / delve asks | 2 / 1 | 1 / 10 |
| `audit_capped` | 0 | 0 |

[C] Source counts are a reproducible proxy using untapped controlled battlefield cards with first-face mana scripts or basic land types. They miss granted abilities and reverse faces and can include unusable sources. The six combined filter/reflection observations are all g45, Fire-Lit Thicket and Cactus Preserve, two candidates. No such combination reached five candidates. Only 47 live non-pass samples combined turn 27+ and five candidates. No successful cut verdict other than `pay_source` appeared. The frames cannot establish which other cuts were tried.

[C] Morning has 49 indexed frames for 48 game IDs. Its complete ends comprise 31 timeout crashes, 12 `draw_clock` crashes, one null-pointer crash and four wins. Three clock-labelled result rows say won. The live snapshot has 155 wins.

[I] The deeper sample improves breadth and reaches late turns. It supplies little evidence about the interacting late payment cases in the brief. A clean completion would establish only the observed sampled continuations.

## 4. Disposition of the December 20 fixes

| Change | Review and remaining test boundary |
|---|---|
| **[R/C] `4c7ab8764c`, O-197** | Prism, restricted X-filter inputs, permission conversion, stack-granted keywords, reflected and floating C have specific repairs. A's boards establish individual witnesses. They omit activation changes, trigger/filter interactions and the impossible Pool board above. |
| **[R/C] `4c7ab8764c`, O-181** | Unattributed faults, richer ask matching and smallest-first total sets address Blaze and Reunion. Identity still omits actual menu identities, repetition and need. `V2Asks:278–286` clears an exhausted union of exclusions. Replay tests do not establish equivalence through changed menus. |
| **[R] `4c7ab8764c` and `5fb40359eb`, O-187/O-188** | Judge drops, above-X bookkeeping, live payment census, quiet recorder listing, skip keys and judge loop restoration address the reproduced cases. The parameter overloads are uncounted on both sides. Repeated callback tests do not cover the heuristic audit trial or arbitrary nesting. |
| **[R/C] O-190/O-196** | Named copies, Clone, face-down spell copies, additional Play branches and empty characteristic lists have repairs. The tests compare selected fields and selected copy paths. `V2Snap:368–385` compares against the current state's intrinsic characteristics, while `V2Know:297` usually writes the paper name. Live g111 s870 shows Waterlogged Teachings on the battlefield with no land characteristics, although its battlefield face is Inundated Archive. Keyword serialization skips `UNDEFINED` and discards later parameters. |
| **[R/C] O-195** | The two-red-creature retry and split-card agreement fix their examples. The multicolour cases and Miracle above remain. Optional-cost truncation is propagated only through surviving options and is absent from `V2Recorder.priority`. |
| **[R/C] `12f2ab84f3`, O-181/O-195** | Live, trial and judge now root the option ability. `refusedIn` removes superseded steps from outer scopes. Convoke order is canonical. It can still forget the final rejected local attempt when the retry limit ends the action. Payment and retarget drops have direct witnesses. The simultaneous-trigger test gap remains. Recorder name, pile, splice and reduction overrides exist, without equivalent end-to-end witnesses for every road. |
| **[R/C] `3eb613ee7d`, O-181** | The filter-land exception fixes that counterexample. The Monument board defeats the revised condition. |
| **[R] O-192** | The random-stream, cap-outcome and face-key assertions are materially stronger. They do not establish general replay parity, every visibility transition or every nested invocation. |
| **[R/C] `df86ff4f88`, `f2a8872e96`** | Snow-trigger provenance, charm X guards, variable traversal and prismatic handling address the named examples. Registered Glittering Frost supports Neon's underlying claim. The Capital City control addresses refused activations alone. The live alarms expose its remaining limitation. |

## 5. The swap and the seat

**[R] Point 12 is stronger, with important limits.** `v2_frame_check.py:265–343,385–486,1557–1594` preserves the number, timing and structural relationships of the opponent's asks, the presence of many visibility fields, the seat's own sight counts on public objects, and information already misclassified as public. Alias collapse does not independently vary every derived identity or ordering. `out` remapping sorts answers even for ordered forms.

[R] Only the base remake reaches encoded comparison, using empty lookup tables and observation-bearing positions. Equal encoder refusal strings compare equal. The three variants compare folded seat inputs. The place check proves a narrow draw transition. None independently redraws the game state that generated a supposedly public field.

### Controller differences beyond the recorded reading

| Road | Pool reach and effect on the frame |
|---|---|
| **[C] Temporary AI identity** | `V2Controller.stock:300–335`, `Player:2689`, `PlayerView:61`. The heuristic is installed as controller and the AI flag updated, including payment rest, probes and priority fallback. Both pools can reach it. The live sample has five stock payment rests. The frame records the outer fallback or counters, not an identity transition. |
| **[R] AI lobby, non-AI controller** | `V2LobbyPlayer`, `AiProfileUtil:162`, `GameCopier:402`, `AnvilRun:1219–1234`. Both pools have AI profiles in their headers. Simulation cloning retains this lobby instead of replacing it as it would a human lobby. AI-controller casts and guarded memory, sacrifice, timing and simulation code can therefore take different branches. No simulation decisions are promised in the real frame. I found no demonstrated unguarded cast failure in these games. |
| **[R/C] Engine branches** | I count 15 `.isAI()` calls in `forge-game`, including view forwarding, and 49 in `forge-ai`. Multi-search is conditional, e.g. Cultivate in both pools, with exceptions at `ChangeZoneEffect:1617`. The engine's AI priority guard exits and logs at 999. v2 checks `streak > 999` on the next priority ask and draws. Cryptic Spires, Camouflage and the named random-copy exceptions are absent from the pools. Single-game matches avoid sideboarding. |
| **[R/C] Screen-only behaviour** | `PlayerController` defaults temporary display to no-op and ordered hand to false. `PlayerControllerHuman` fills these and presents affected cards, prompts and payment controls. Both pools reach Play effects and hand changes. v2 supplies its own choices and observations, without the screen's extra context. `confirmAction` discards message, card-to-show, options and params. Human variable reduction defaults to maximum, v2 asks. I found no applicable `UpTo` reduction or Flash-style `UnlessUpTo` in the two pools' first-face scripts. No GUI-null failure was established. |
| **[R/C] Control and opponent** | O-199 holds for Opposition Agent, Emrakul, Dominion Bracelet and Cruel Entertainment, including the two-player script of the latter. `PlayEffect:221` and `MagicStack:659` add another route through Word of Command, absent from both pools. The fresh AI produces no v2 asks. O-200 remains a real opponent difference, although the AI lobby still supplies a profile to code that reads the lobby directly. |

## 6. Corrections to the written record

| [R] Quoted wording | [C] Correction |
|---|---|
| “A scan of the 2,332 mana abilities in the cardsfolder found none that turns another’s condition on within one payment.” | Tower and Dignitary do. “The seat pays mana first” is also too broad. `CostTap` orders at −1, mana at 0 or 200. |
| “An open option is judged on twice the seeds when the audit reads its cuts.” | Only qualifying open X options receive the doubled schedule. |
| “It also refused 131 X plays above a top.” | 131 aggregated X-option refusal verdicts. The counters do not establish 131 above-top attempts. |
| “A cut pick counts only where the engine accepted it.” | The implementation tests two aggregate quantities, without tracking the enclosing attempt. |
| “The fork's tests enumerate small boards whole” and “every bound inside an action that stands is read and not applied” | The walk is bounded, tests prescribe answers, and several eligibility and rejection rules remain shared. |
| “Each marks the yes and every ask after it” | Only the interval the controller identifies. Game 16 contradicts the general claim. |
| “There it pays without the guards it keeps for an AI seat” | `stock()` installs the AI controller for the payment. |
| “It leaves mana abilities out.” / “The heuristic answers two catalogue asks” in `v2-controller.md` | Nonplain mana abilities are normally listed. Names and piles are now seat asks. The document still describes v5 in several sections. |
| “The cross-check is the auto-payer under a mark” | There is also a seeded seat judge. The published acceptance script still reads only the former's verdict matrix. |

### Comparison with the earlier reviews

[R/C] I agree with Astra and Neon on holding the chain. Their reproduced individual payment boards, the three demonstrated face leaks, judge-generated drops, stale loop state, the mismatched ability roots and the missing recorder overrides have received real fixes. I would retire those specific reproductions.

[I] I would keep open **Astra §§1h, 3–5, Neon's N8–N10 and N21 in substance, and Opus's v5 decision-record and swap concerns in their remaining forms**. The new witnesses change the reasons. I found a direct counterexample to the dismissal of source enabling, a live duplicate agreement beyond the split-card example, and a shared rejection the new judge cannot challenge. I do not claim that the earlier speculative visibility paths are demonstrated leaks.

**[I] The cheapest next proof is a small one.** Require the Monument, Dignitary, multicolour convoke and Miracle witnesses, a nested-failure audit witness, and a reporting fixture containing each of the three live judge alarms. Require the repaired report to fail on those alarms and on incomplete evidence. Only then spend the full proof-chain run.
