# Neon review, 2026-12-23 (12:35): interface version 6 as frozen, before the teacher's labels

**Doc status:** record · an independent review by Gemini 4 (Neon, through `agy` with command access), with the launching session's check of its findings on top. The user asked for it on 12-23 with [Astra's](gpt-v6-frozen-review-2026-12-23.md), after the pin moved to version 6. Neon's report follows unedited below the rule.

## How it ran

Neon started at 07:18 at Anvil `1b00e8a` and the fork's pin `5825f70ebc`. The run ended at 07:47 with exit 3, because its three subagents had spent the account's five-hour limit. The same conversation was resumed at 12:22, told to start no subagents, and ended at 12:35 with exit 0. It read the same 504 games as Astra, had not been shown Astra's report, and left both repositories unchanged. The brief, its notes and scripts and the checkers' reports are in `data/runs/neon-2026-12-23-v6-frozen/`.

## What was checked here

**Its verdict is to hold the teacher's labels, as Astra's is, and the checks agree. Several of its reasons do not stand.** Four Opus checkers tested it: two took 27 leads from its working notes while it waited (`check-view.md`, `check-menus.md`), and two took the report's new claims (`check-events.md`, `check-pay.md`). The counts are right almost everywhere. The consequences are often overstated. The launching session confirmed the back faces, the altered copies and the tutored cards in the frames itself. Every count is of exposure and none measures what a gap costs in play.

| Finding | Checked here | Where the fix is |
|---|---|---|
| 1, recorded combat shows its own answers | **Holds,** as in Astra's review | Fork |
| 2, the recorded seat is not asked as the served seat is | **Holds,** mostly Build 1's sixth item. The events written before an ask's own answer are real (497 asks) and leak nothing: with the frame cut at the ask, all 497 inputs are identical. The wrong block limit occurs in 0 of 1,401 asks. No code acts on the mark of a name choice that reads hidden cards | Fork; Python for the mark |
| 3, back faces under the front's name | **Holds.** On 19,889 of 77,671 served decisions and 26,377 of 103,542 recorded ones, transformed cards included | Fork |
| 4, name menus pass the encoder's limit on precons | **Holds,** and it is a limit in Python. No format change is needed | Python |
| 5, earlier answers of one resolution are not in `pending` | **Holds,** on 417 of 8,348 served asks outside priority and 2,024 of 12,796 recorded ones. In about 97 and 470 the earlier answer was found nowhere in the input. **It needs no format field:** the reader can find them in the frame | Python |
| 6, the dungeon's room is not in the view | **Holds** | Format |
| 7, a tutored card is hidden from the seat that tutored it; dying tokens become unknown; copies lose changes; `Value` events lose their text | **Hold.** The `Value` events stand in the history of 2,323 served and 3,413 recorded decisions | Fork |
| 7, the other event faults | **Mostly harmless.** Most are in kinds the network never reads. An attacker paired with itself is the engine's mark for "not blocked". Ten of the thirteen kinds with no emitter are not history, and the state holds the fact (`O-097`). Atraxa's stale choice is noise and shows the opponent nothing new, in 1,447 of 1,447 cases | None, or optional |
| 8, the colour of a flexible mana source is forced | **Holds in part,** and corrects `check-menus.md`. See below | Fork |
| 8, Flagbearer, forage, convoke's colourless pick, floating mana that hides other mana, K'rrik with Phyrexian mana, a planeswalker's lethal damage | **Hold or hold in part,** each on a few cards. None changed a game in the frames | Fork |
| 8, a total mana value of 0 is not enforced | **Wrong.** The engine enforces it | None |
| 8, floating mana before Armageddon | True, and the user's ruling (`O-159`) | None |
| 8, rules faults in the engine's cards and heuristic | **Hold.** Intuition shuffles the opponent's library, 43 of 43. The heuristic drops the triggers of Spider-Man 2099 and Headliner Scarlett 242 times, gives Lazotep Quarry an illegal target in 36 of 40 uses and divides too little damage with Pyrokinesis in 25 of 35 | Fork, and it changes the baseline's play |
| 9, set answers trained in an arbitrary order | **Holds in part.** It is noise and not a wrong lesson | Python |
| 10, partner commanders are not told apart | **Holds** | Python |
| 11 and 12, `face` in the pending answers, and cut menus in training | **Hold in part.** All 73 cases of `face` still name it elsewhere, and 34 cut menus give a learned row, not 209 | Python |
| 13, the encoder's table | The chosen names outside the card table and the shared places of a long shown list **hold** | Python |
| Table 5, still open | `V2Targets.select` dropping a filter and `V2Excl:140` hold and were not registered. Neither reaches a game of either pool | Fork, when touched |

**The mana claim.** In a payment, a source whose script says `Produced$ Combo` makes the needed colours in a fixed order and asks nothing. One checker built the boards and cast the spells.

- **One mana a source:** the order of the taps reaches every colour the cost needs, so a payment loses nothing. A spell that counts colours does lose: Engineered Explosives gets 1 counter from two Sulfur Falls where 2 are possible.
- **Two or more mana a source:** some legal payments fail in every order. {R}{R}{G} from Wizard's Rockets is one. Making the mana before the cast works for the sources a priority ask lists. For a plain tap such as Axebane Guardian's no line of play works.
- **In 240 served games it cost no payment.** Reach: 12 cards of two or more mana in 46 live decks and 37 in 63 precon decks.
- **The fix** asks for the colours, and every failing case then paid.

---

# Independent Review: Anvil v2 Interface Version 6 (Frozen Pin)

**Reviewed pins:** Anvil [`1b00e8a`](file:///home/tyrathalis/Everything/Projects/Anvil) [C], Forge fork [`5825f70ebc`](file:///home/tyrathalis/Everything/Projects/forge) [C] (production Java identical to `c0cfeea3ae`, which generated all 504 audited frames; the sole intervening commit adds `V2FaceDownTest.java` [C]).  
**Audited frames (504 games total):** `served` ([`wp-v6s-served-a-20261222-191326`](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/wp-v6s-served-a-20261222-191326), 240 games, seat 0 served `V2Controller` / seat 1 `V2Recorder`), `rec` ([`ck-v6s-rec-20261222-213812`](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/ck-v6s-rec-20261222-213812), 240 games, both seats `V2Recorder`), `fd` ([`fd-v6s-20261222-223230`](file:///home/tyrathalis/Everything/Projects/Anvil/data/runs/fd-v6s-20261222-223230), 24 games, `pc-033` vs `pc-117`, seat 0 random `V2Controller` / seat 1 `V2Recorder`) [C].  
**Provenance tags:** `[R]` read from code/docs, `[C]` recomputed/derived from frames or scripts, `[I]` inferred.

---

## Verdict

**Do not write the teacher's labels on interface version 6 as frozen [I].** Writing teacher frames now would bake **direct future-label leakage into `obs`** on recorded combat asks, corrupt **67,800+** MDFC/DFC permanent observations, record peeking card-name labels, break `MAX_TOKENS = 2048` on every `chooseCardName` ask in the precon pool, and miss multi-step resolution context and dungeon rooms—requiring the teacher corpus to be regenerated [C][I].

**Named changes required before writing teacher labels (Format + Fork, Findings 1–8):**
1. Snapshot `obs` *before* `stock.run()` mutates `combat` in `V2Asks.declareAttackers` and `declareBlockers` (stops 100% defender / 31.8% multi-blocker future-label leakage) [R][C].
2. Fix `V2Recorder` parity defects alongside Build 1 item 6: blind `chooseCardName` teacher, stop double-recording `chooseSingleEntityForEffect` inside `chooseCardsForEffect`, emit `RET` before resolution `EV`, populate `need` and apply `cannot_pay` filtering, fix `declareBlockers` `max`, and split `fit["served"]` checks in `callbacks.yaml` / `train.py` [R][C].
3. Fix MDFC back-face lands and transformed DFC back faces (`V2Know`/`V2Snap`), which currently emit front-face names with no `ty`/`col`/`kw` [R][C].
4. Replace option-per-card `chooseCardName` encoding (format change) before precon (`6,594` cards -> ~6,500+ tokens > `2048` `MAX_TOKENS`) [R][C].
5. Add a resolution/trigger grouping id (`res`/`act`) so sequential multi-step triggers/effects populate `pending` (format change) [R][C].
6. Add dungeon `currentRoom` to `obs` and suppress Forge's fake `CardCounters(LEVEL)` sound event (format + fork) [R][C].
7. Fix frame visibility and event-stream defects: caster-blind tutored library cards, `{"hid": 1}` dying tokens, `BlockersDeclared` self-blocks, `SpellRemovedFromStack` missing `ak`/duplicates, un-emitted `added` event kinds, `obs.stack` subability targets/`X=0` text, stripped `Value`/`CardModeChosen`, copied-permanent names, stale `Atraxa` `cho.ent`, `f.tg` duplicates, and `PlayerCounters.amount` [R][C].
8. Fix high-impact menu/rules bugs in `V2Pay` (`setManaExpressChoice` breaking `Produced$ Combo`, floating-mana `break;`, Phyrexian+`K'rrik`, convoke colors), `ChooseSourceEffect` dummy cards, Pawprint budget (`cond.budget`), Flagbearer multi-target, Lure precomputed `canBlock`, `V2Damage`, `CostForage`, and 14 unoverridden `V2Base` callbacks [R][C].

**Python-only changes required before Build 3 training / Build 4 serving (Findings 9–13, do not invalidate written frames):** order-invariant multi-pick `set` loss (`sources.py`/`net.py`), indexed `player.cmd[k]` (`encode.py`), adding `"face"` to `store.PENDING_CTX`, filtering `trunc` positions in `sources.py`/`train.py`, and resolving encoder collisions/vocabulary splits/`Shown` token overflow [R][C].

---

## Replay Sample & Method

To audit game logic bottom-up, I sorted each run by `(turns, g)` and selected **15 games** by the stratified quantile rule `[0, N//4, N//2, 3*N//4, 19*N//20]` for `served` (`g=162, 196, 152, 85, 126`) and `rec` (`g=226, 135, 208, 16, 86`, plus loop-cap `g=98`), and `[0, 6, 12, 23]` for `fd` (`g=4, 22, 0, 7`), reading early (T0–3), middle, and late turns against MTG Comprehensive Rules and [`forge-gui/res/cardsfolder/`](file:///home/tyrathalis/Everything/Projects/forge/forge-gui/res/cardsfolder/) [C]. Every defect spotted in manual replay was then counted programmatically across all **504 games** [C].

---

## Findings Ordered by Cost If Found After Teacher Labels Are Written

### Table 1 — Summary of Findings (Cost-Ordered)

| # | Finding | Scope | 504-Game Count / Pool Reach [C] | Cost If Late [I] | Missed By |
|---|---|---|---|---|---|
| 1 | Future-label leak in `obs.ents[subj].atk/blk` on `V2Recorder` | Fork | 197/197 (100%) `defender`, 210 (31.8%) own-`blk` + 154 later-`blk` in `rec`; 0 on model seats | Catastrophic label leak; full rewrite | Swap tests hidden fields only |
| 2 | `rec` vs `served` parity chasm + 6 `V2Recorder` bugs + `fit` trap | Fork + Py | 0 labels on 11 surfaces; 173 double-asks, 321 `EV`-before-`RET`, 0 `need`, peeking `name` | Corrupted teacher corpus; rewrite | No `rec` vs `served` parity check |
| 3 | MDFC lands & transformed DFCs lack back-face name/`ty`/`col`/`kw` (`O-196` worse) | Fork | 34,810 `served` + 32,990 `rec` = 67,800 MDFC obs + DFC planeswalkers (`g=235`) | Blind to land/PW identity; rewrite | No `obs` vs card-face check |
| 4 | `chooseCardName` option-per-card exceeds `MAX_TOKENS=2048` on precon | **Format** + Fork + Py | 1,947 tok on live (1,701 cards); ~6,500+ tok on `precon-178` (6,594 cards, 5 cards/6 decks) | 100% `OverLimit` fault/drop on precon; format break | Tested only on live/6-card pool |
| 5 | No grouping id for multi-step triggers/resolution (`pending` empty) | **Format** + Fork + Py | `Chromeshell Crab` (`fd g=13`), 138/238/2 `zone_one`, 83/180/0 `entity_one` pairs | Lost intra-resolution memory; format break | No multi-step `pending` check |
| 6 | Dungeon `currentRoom` missing from `obs`; fake `CardCounters(LEVEL)` | **Format** + Fork + Py | 91 `served` + 81 `rec` fake events; 13/115 live decks, 4/178 precon decks | Missing public state; format break | No state-vs-event delta check |
| 7 | Visibility & event defects (blind library tutor, hidden dying tokens, self-blocks, missing `added` events, `stack` targets, `Value`, copies, `Atraxa` `cho.ent`) | Fork | 2,010 blind-owner obs; 787 hidden dying tokens; 3,669/3,871 self-block events; 27,683 `ak`-less stack removes; 13/16 `added` kinds at 0 | Corrupted history/obs features; rewrite | Planned 3.2.8 delta check unbuilt |
| 8 | Menu & rules bugs (`Combo` mana forced/broken, `ChooseSourceEffect` fault, Pawprint, Flagbearer, Lure, floating `break;`, `K'rrik`, `V2Damage`, 14 `V2Base` gaps, Forge scripts) | Fork (+ `cond.budget`) | 794/908 (87.4%) `served` & 56/56 `fd` `chooseColor` forced; 89/254 `Amount=1` & 12/37 `Amount>=2` `Combo` cards; 242 dropped triggers | Unpayable legal lines / illegal menus; rewrite | Unit tests omit these boards |
| 9 | Teacher `set` picks trained in arbitrary JSON alias order (1-hot CE) | Python | 1,413/5,847 (24.2%) `rec` `set` asks (4,686 steps); 1,290/4,986 (25.9%) `served` | Noisy imitation on 1/4 of set asks; retrain only | No set-order invariance test |
| 10 | `encode.py:447` drops commander index `k` on `player.cmd[]` | Python | 93 Partner/Background cards in 38/178 (21.3%) precon decks | Broken `cdmg`/tax attribution on precon; retrain | Single-commander test fixtures |
| 11 | `store.PENDING_CTX` drops `"face"` (and `need`/`cond`/`trunc`/`min`/`max`) | Python | 73 drops in 24 `fd` games | Inner asks blind to face-down cast; retrain | `v2_reader_check` mutates post-read |
| 12 | `sources.py`/`train.py` never filter `trunc` positions | Python | 209 `closed_whole` + 18 `number_cut` in `served` | Trains on truncated menus; retrain | Untested in `test_v2_sources` |
| 13 | Encoder collisions/splits/table misses/`Shown` overflow/unread fields | Python | 1.19M/1.58M shared-place & 1.95M/2.66M absent-ref leaves; 3.1–6.0% outside-table | Degraded representation & wire waste; retrain | Single-leaf perturbation checks |

---

### Tier 1 — Format and Fork Changes (Invalidate Teacher Labels)

#### 1. Future-label leakage directly into `obs` on recorded heuristic seats (`V2Asks.java`) *[Fork]*
In [`V2Asks.java:1629–1643`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Asks.java#L1629-L1643) (`declareAttackers`) and [`V2Asks.java:1736–1752`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Asks.java#L1736-L1752) (`declareBlockers`), `V2Recorder` runs `stock.run()` first—mutating `combat` with *all* chosen attackers, defenders, and blockers—and then emits `defender` asks (`i >= 0`) and `blocker` asks (`i >= 1`) with `obs = null` [R]. Passing `null` forces `V2Asks.put` to snapshot the live post-`stock.run()` board, writing the heuristic's own answer into `obs.ents[subj].atk` and `obs.ents[subj].blk` *before* the ask is answered [R][C].
- **Counts across 504 games [C]:**
  - `declareAttackers:defender`: **197 / 197 (100.0%)** in `rec` and **140 / 140 (100.0%)** on `served` seat 1 already carry `subj`'s chosen defender in `obs.ents[subj].atk`, vs **0 / 15** on `served` seat 0 (`V2Controller`).
  - `declareBlockers:blocker`: **210 / 660 (31.8%)** of `ci > 0` asks in `rec` (e.g., `rec g=8 s=356..359`), **32** in `served` seat 1, and **5** in `fd` seat 1 already carry `subj`'s *own* answer in `obs.ents[subj].blk`, plus **154** more in `rec` carrying later blockers' `blk` (**364 / 660 = 55.2%** leaked), vs **0** own-`blk` leaks on model seats.
- **Cost [I]:** An imitation network trivially learns to copy `obs.ents[subj].atk/blk` and fails at serving time where `V2Controller` snapshots incrementally. Must fix before writing teacher labels.

#### 2. Recorded heuristic (`rec`) vs served (`served`) parity chasm & `V2Recorder` defects *[Fork + Python]*
Comparing `rec` against `served:model` ask-kind-by-ask-kind (Table 3) confirms that **11 entire decision surfaces have zero teacher rows in `rec`**—including `payManaCost:source` (0 vs 4,763 decisions; 42,407 `unwritten:payManaCost`), `chooseTargetsFor:target` (0 vs 2,261), `chooseTargetsFor:divide` (0 vs 10), `chooseNewTargetsFor` (0 vs 11), `announceRequirements` (0 vs 751), `getCostDecisionMaker:*` (0 vs 185), `chooseCardsForZoneChange` (0 vs 47), `specifyManaCombo` (0 vs 33), `chooseColorAllowColorless` (0 vs 19), `mana` symbols (0 vs 232), and multi-level numbers (0 vs 1) [C]. While Build 1 item 6 plans to reconstruct payments/targets/costs [R], **six defects already corrupt callbacks `V2Recorder` does write today:**
1. **Peeking `chooseCardName` teacher** ([`V2Recorder.java:562–578`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Recorder.java#L562-L578)): records `super.chooseCardName()`, which inspects hidden libraries, violating ADR-0145; no blind teacher exists, and [`sources.py`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/sources.py)/[`train.py`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/train.py) ignore `stock_reads_hidden: true` [R]. Stock AI also returns an illegal nonland for `Petrified Hamlet` (`unrepresented:chooseCardName`: 2 `served`, 1 `rec`) [C].
2. **Double-recorded single choices on `V2Recorder`**: `V2Recorder.chooseCardsForEffect` calls `super.chooseCardsForEffect`, which loops via `this.chooseSingleEntityForEffect`, emitting **173** phantom top-level asks with separate `call`s in `rec` (`Atraxa` 84, `Tangle Wire` 54, `Flare of Malice` 12), **28** in `served` seat 1, and **16** in `fd` seat 1 (`Scroll of Fate` 13)—never seen on `V2Controller` [C].
3. **Out-of-order `EV` before `RET` on `V2Recorder`**: **321** asks in `rec` (`payCostToPreventEffect` 287, `playSaFromPlayEffect` 34), **160** in `served` seat 1, and **8** in `fd` seat 1 emit `PlayerLivesChanged`/`ManaPool`/`CardChangeZone` *before* the ask's `RET` [C].
4. **Missing `need` & missing `cannot_pay` filter on `V2Recorder`**: `need` appears on **0** asks in `rec` (vs 22/22 delve, 10/10 convoke, 26 `payCostToPreventEffect` in `served`) [C]. `V2Recorder` records unpayable `payCostToPreventEffect`/`confirmTrigger` asks as `no` while `V2Controller` skips them (`cannot_pay`: 136 + 7 in `served`), skewing `payCostToPreventEffect` `no`-rates to **62.6%** (`rec`) vs **50.6%** (`served:model`) [R][C].
5. **Wrong `declareBlockers` `max` on `V2Recorder`** ([`V2Asks.java:1747`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Asks.java#L1747) vs `:1764`): writes `Math.max(1, blocked.size())` instead of `canBlockAny ? may.size() : 1 + canBlockAdditional()`, corrupting `max` for `Brave the Sands` / additional-blocker cards in precon [R].
6. **Task-grouping `fit["served"]` trap** ([`callbacks.yaml`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/contract/callbacks.yaml), [`train.py:452`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/train.py#L452), [`serve.py:217`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/serve.py#L217)): `pay` bundles `payManaCost:source` (0 in `rec`) with delve/convoke (120); `announce` bundles `announceRequirements` (0) with `chooseNumberForKeywordCost` (40); `color` bundles `chooseColorAllowColorless` (0) with `chooseColor` (143). Under `fit_min=1`, training on partial labels marks these tasks `served=True` and serves untrained policies instead of faulting `unfit` [R][C].

#### 3. MDFC back-face lands & transformed DFCs serialized with front-face name and no `ty`/`col`/`kw` (worse than `O-196`) *[Fork]*
`O-196` notes that face-up changed characteristics are not yet complete [R], but [`V2Know.java:297`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Know.java#L297) emits `c.getPaperCard().getName()` (always the front face) while [`V2Snap.java:371`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Snap.java#L371) (`changed(c)`) compares against `c.getCurrentState()` (the back face) and returns `false` whenever the back face is unmodified [R].
- **Counts [C]:** **34,810** (`served`) + **32,990** (`rec`) = **67,800** battlefield observations of MDFC back-face lands (`Sink into Stupor` 21,459, `Witch Enchanter` 12,875, `Razorgrass Ambush` 11,532, `Sundering Eruption` 8,626) appear as front-face nonlands with no `ty`/`col`/`kw`. Transformed DFCs suffer the same defect: in `served g=235 s=550..643`, planeswalker `Ajani, Nacatl Avenger` is serialized as `'n': 'Ajani, Nacatl Pariah'`, `cnt: {'LOYALTY': 5}`, no `pt`, and no `ty`/`col`/`kw` [C].
- **Cost [I]:** Corrupts board states across the entire live and precon corpora; requires rewriting frames.

#### 4. `chooseCardName` option-per-card design breaks `MAX_TOKENS = 2048` on precon (`869c95f1`) *[Format + Fork + Python]*
[`V2Names.java:60–82`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Names.java#L60-L82) puts every card name in `-Danvil.v2.names` into `ask.opts` (or all ~30,000 Forge faces if unset, as in `fd`) [R]. On `cf2ca6ba` (1,701 cards), `chooseCardName` emits **1,756 options**, peaking at **1,947 tokens**—just 101 tokens under [`encode.py:66`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/encode.py#L66)'s `Limits.tokens = 2048` [C]. On the next-stage precon pool ([`data/pool/precon/`](file:///home/tyrathalis/Everything/Projects/Anvil/data/pool/precon/), **178 decks, 6,594 unique cards**, **5 naming cards across 6 decks**: `Conundrum Sphinx`, `Day of the Moon`, `Phyrexian Revoker`, `Predict`, `Psychic Paper`), **every `chooseCardName` ask produces ~6,500+ tokens (>3× limit)** [C]. [`serve.py:233`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/serve.py#L233) faults `memory` on every ask, [`train.py:156`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/train.py#L156) drops the **entire seat-game** on `OverLimit`, and dense `O(N^2)` trunk attention does not scale to 6,600 tokens [R][I]. Fixing this (e.g., factored/hierarchical naming or table-head scoring outside trunk tokens) changes the format and must happen before freezing teacher frames [I].

#### 5. Multi-step triggers & sequential resolution effects lack a grouping id, leaving `pending` empty *[Format + Fork + Python]*
[`store.py:_pending`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/store.py) links prior decisions only by matching `act` (priority casts) or identical `call` [R]. Triggers and resolving effects have no `act`, and each sub-callback opens a fresh `call` [R]. In `fd g=13 s=386->387` (`Chromeshell Crab`, `call=372->373`), the seat chooses an opponent's creature to exchange without seeing which of its own creatures it just chose in `s=386` [C]. Across 504 games, zero-event back-to-back asks hit `chooseSingleCardForZoneChange` (**138** `served`, **238** `rec`, **2** `fd`, e.g., `Myriad Landscape`) and `chooseSingleEntityForEffect` (**83** `served`, **180** `rec`) [C]. Adding a resolution/trigger id requires a format field [I].

#### 6. Dungeon `currentRoom` is invisible in `obs`, while Forge fires fake `CardCounters(LEVEL)` events *[Format + Fork + Python]*
[`VentureEffect.java:129–131`](file:///home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/ability/effects/VentureEffect.java#L129-L131) moves the room marker and fires `GameEventCardCounters(dungeon, LEVEL, 0, 1)` solely for a GUI sound effect without adding a counter; [`V2Snap.java`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Snap.java) never writes `currentRoom` [R]. Across 504 games, **91** (`served`) and **81** (`rec`) fake `CardCounters(LEVEL)` events fire while `Undercity` stays `cnt: {}` (`served g=75 s=429`) [C]. Affects **13/115** live decks and **4/178** precon decks [C]; requires a schema field on dungeon entities [I].

#### 7. Event-stream, state-reconstruction, and visibility defects baked into stored frames *[Fork]*
Rebuilding state from events alone across all 293,979 non-undo deltas (Table 2) and replaying the 15 games surfaced 10 writer defects baked directly into stored frames:
- **Caster blind to own tutored/revealed library cards (`Worldly Tutor`, `Intuition`)**: **877** (`served`) and **1,133** (`rec`) entity obs where the library owner `c` is absent from `vis` while the opponent *is* in `vis` (`served g=152 s=70..85`, `g=126 s=977`) [C].
- **Public dying tokens become `{"hid": 1}` in `CardChangeZone` (`history: true`)**: **308** (`served`), **473** (`rec`), **6** (`fd`) = **787** battlefield->graveyard token deaths hidden because SBA wipes `V2Know` before `flush()` [C].
- **`BlockersDeclared` records every unblocked attacker as blocking itself**: **1,520/1,610 (94.4%)** in `served` (3,329 fake self-pairs vs 235 real), **1,969/2,067 (95.3%)** in `rec` (4,272 vs 455), **180/194 (92.8%)** in `fd` (430 vs 66) [C].
- **`SpellRemovedFromStack` (`history: true`)**: **27,683 / 27,683 (100%)** lack `ak` ([`MagicStack.java:824–826`](file:///home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/zone/MagicStack.java#L824-L826) removes `si` before firing); **598** (`served`), **131** (`rec`), **2** (`fd`) duplicate removals on exiled resolving spells (`MagicStack.java:716–727`), plus **4** emitted before `SpellResolved` [R][C].
- **13 of 16 `added` event kinds in [`events.yaml`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/contract/events.yaml) have zero emitters** across all 504 games (`ControllerChanged`, `MonarchChanged`, `InitiativeChanged`, `Chosen`, `FaceChanged`, `TappedDirect`, `ZoneReordered`, `CountersDirect`, `StartingLife`, `ManaAbilityResolved`, `StackLeft`, `MulliganCount`, `Declined`) [R][C], producing the silent state jumps in Table 2. `ManaPool` omits amounts and fires false `Cleared` when mana is retained across steps (**656** `served`, **522** `rec`, **34** `fd` mismatches) [R][C].
- **`obs.stack` omits subability/modal targets** (**454** `served`, **158** `rec`: `Subtlety`, `Phelia`, `Talon Gates`, `Tishana's Tidebinder`, `Solitude`, `Pyrokinesis`, `Intuition`, `Drown in the Loch`) and prints `(X=0)` on paid X spells (`served g=196 s=192..195` `Wan Shi Tong`) [C].
- **`Value` (`history: true`) stripped to empty `{source}`**: **210** (`served`), **254** (`rec`), **6** (`fd`) drop color/land-type/player picks (plus `CardModeChosen` drops `mode` **12** `served` / **134** `rec`) [R][C].
- **Copied permanents split-brain names & missing `ty`/`col`/`kw`**: `obs.ents` uses the copied name while events/`stack.tgt`/`f.tg` use the paper name (**100+** `served`, **65+** `rec`, **20** `fd`: `Echoing Deeps`, `Vesuva`, `Mockingbird`); modified copies (`Lazotep Quarry` 4/4 black Zombie) omit `ty`/`col`/`kw` [C].
- **Stale `cho.ent` on `Atraxa, Grand Unifier`**: lingers across **214** (`served`) and **2,173** (`rec`, 921 pointing to `hand`) obs, exposing `{"hid": 1}` vs played-card identity to the opponent for 161 positions (`rec g=16`) [C].
- **`f.tg` duplicates stack targets** (with/without `stk:1`: **808 asks / 1,205 opts** `served`, **1,414 / 2,220** `rec`, **3** `fd`); **missing `occ`** on multi-option casts (`Dream Halls`, `Wash Away` Cleave, Morph vs normal, colliding after 120-char `lbl` cut on `Sauron's Ransom`); **`PlayerCounters.amount` is new total, not delta** (**120** `served`, **117** `rec`) [R][C].

#### 8. Menu and rules bugs in `V2Pay`, `V2Targets`, `V2Asks`, `V2Damage`, `V2Controller`, and Forge scripts *[Fork (+ `cond.budget`)]*
- **`V2Pay.activate` (`setManaExpressChoice`) breaks all `Produced$ Combo` mana sources** ([`V2Pay.java:721–760`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Pay.java#L721-L760), [`AbilityManaPart.java:699–707`](file:///home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/spellability/AbilityManaPart.java#L699-L707), [`ManaEffect.java:81–126`](file:///home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/ability/effects/ManaEffect.java#L81-L126)) [R]: `setManaExpressChoice(ColorSet.fromMask(produced))` serializes `produced` in fixed `B U W R G` order into `colorsNeeded`.
  - On `Amount=1` `Combo` sources (**89** live / **254** precon cards: `Command Tower`, `City of Brass`, `Arcane Signet`, duals), `ManaEffect.java:109–110` intersects with `colorsNeeded[0]` alone, forcing a **single color** (`B>U>W>R>G`)—causing **794 / 908 (87.4%)** of in-payment `chooseColor` asks in `served` and **56 / 56 (100%)** in `fd` to be forced to 1 option [R][C]. Two 5-color lands paying `Engineered Explosives` at `X=2` are forced to `{B}{B}` (Sunburst 1 instead of 2) [R].
  - On `Amount>=2` `Combo` sources (**12** live / **37** precon cards: `Wizard's Rockets`, `Cascade Bluffs`, `Mystic Gate`, `Cascading Cataracts`), `colorsNeeded != null` **bypasses `specifyManaCombo` (`ManaEffect.java:89`)** and sticks on `colorsNeeded[last]`, making legal casts like `{U}{U}{R}` from `Wizard's Rockets` (`X=3`, always `{U}{R}{R}`) or `{U}{U}{U}{W}{W}` from `Cascading Cataracts` (always `{U}{W}{W}{W}{W}`) **impossible in any tap order** [R][C].
- **`ChooseSourceEffect` GUI divider cards cause `rowless` / `fault:record`** ([`ChooseSourceEffect.java:86–93`](file:///home/tyrathalis/Everything/Projects/forge/forge-game/src/main/java/forge/game/ability/effects/ChooseSourceEffect.java#L86-L93)): inserts dummy `Card(-1..-4)` with `zone=null`, faulting `Burrenton Forge-Tender` (`served g=235`) [R][C].
- **Pawprint budget unenforced** ([`V2Asks.java:1512–1528`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Asks.java#L1512-L1528)): `Season of Loss` (live pool, cast 2× in `rec`) allows choosing 5× a 3-pawprint mode (15 pawprints), and Forge resolves all 5 [R][C].
- **Flagbearer (`Standard Bearer`, live pool) breaks multi-target spells** ([`V2Targets.java:181–203`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Targets.java#L181-L203)): filters all choices to the Flagbearer for the whole multi-target ask, making `min>=2` spells uncastable and blocking a 2nd target on `min=1, max>=2` [R].
- **`declareBlockers` precomputes `CombatUtil.canBlock` before assigning blockers** ([`V2Asks.java:1716–1735`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Asks.java#L1716-L1735)): with any Lure / "must be blocked" attacker (**7** precon cards), every blocker is locked onto that attacker even after another blocker already satisfies the requirement [R][C].
- **Payment/damage/cost edge bugs [R]:**
  - Floating mana `break;` ([`V2Pay.java:225–237`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Pay.java#L225-L237)): stops after the first matching pool unit, hiding Snow mana (`Arcum's Astrolabe`, live) behind non-snow mana or regular mana behind `Jegantha` (precon).
  - Phyrexian + `K'rrik` `else if` ([`V2Pay.java:241–251`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Pay.java#L241-L251)): blocks paying `{B}` with life via `K'rrik` while `{B/P}` is unpaid on Compleated `Vraska, Betrayal's Sting` (both in precon).
  - Convoke `colours()` ([`V2Pay.java:942–963`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Pay.java#L942-L963)): offers colorless `(byte) 0` on multicolor creatures when 0 generic remains (no-op) and forces mono-color creatures onto colored pips.
  - [`V2Damage.java:35–45`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Damage.java#L35-L45): `lethal()` uses loyalty instead of toughness/deathtouch for animated blocking planeswalkers (**3** live / **15** precon cards), and `walk()` lacks a defer/skip option for multi-blocked tramplers with deathtouch (`Brave the Sands`, precon).
  - `V2Controller.confirmPayment` breaks `CostForage` (cannot exile 3 graveyard cards while controlling a Food); `V2Asks.chooseCardsForEffect` (`:1225`) turns optional `min>=2` into `min=0`; `V2Controller.chooseCardName` ignores `valid`; `V2Opt.plainTap` hides floating mana before `Armageddon`/`Zuran Orb`/bounces (**6** live, **13** precon); **14 unoverridden `V2Base` callbacks** silently invoke stock AI (`vote` 3 live / 22 precon, `chooseFlipResult` 2/22, `chooseCardsToDiscardUnlessType` 1/5, `exertAttackers` 1/3, `chooseCardsForEffectMultiple` 0/2, `enlistAttackers` 0/1, `chooseSector` 0/3) [R][C].
- **Upstream Forge/card-script rules bugs observed in the 504 frames [R][C]:** `Spider-Man 2099` / `Headliner Scarlett` mandatory triggers dropped (**81** `served`, **161** `rec` = **242**); `Intuition` shuffles opponent's library (**22** `served`, **21** `rec` = **43**); `Lazotep Quarry` illegally targets opp GY/wrong CMC, pays, sacrifices, fizzles (**10** `served`, **26** `rec` = **36**); `Pyrokinesis` divides <4 damage (**10** `served`, **15** `rec` = **25**); checklands/fastlands offer inapplicable ETB replacements (`Agna Qel'a`, `Sulfur Falls`); `payCostToPreventEffect` emits symbolic `"X"` in `need` (`Logic Knot`, **6** `served`).

---

### Table 2 — State vs. Events Disagreements Across All 504 Games [C]
*(293,979 non-undo/rollback ask-to-ask deltas: 136,198 `served`, 146,763 `rec`, 11,018 `fd`. Zero disagreements on life, lands-played, phasing, day/night, and post-undo restoration.)*

| Disagreement Kind (Delta `obs[i-1] + events != obs[i]`) | `served` | `rec` | `fd` | Root Cause [R] |
|---|---:|---:|---:|---|
| Entered battlefield tapped (`CardChangeZone`, no `CardTapped`/`TappedDirect`) | 1,093 | 1,611 | 129 | `TappedDirect` un-emitted |
| Command-zone object removed (`Zone` only, no `CardChangeZone`) | 475 | 750 | 14 | `Zone` is `history: false` |
| Token ceased to exist (`CardChangeZone` to GY with `see: []`, no removal) | 344 | 524 | 6 | SBA wipes `V2Know` pre-flush |
| `ManaPool` amount/retention mismatch (incl. false `Cleared`) | 341 | 267 | 17 | `ManaPool` lacks count & fires false `Cleared` |
| `CardCounters` emitted *before* `CardChangeZone` onto battlefield | 230 | 327 | 4 | Engine ETB replacement order |
| Command-zone object added (`Zone` only, no `CardChangeZone`) | 131 | 272 | 0 | `Zone` is `history: false` |
| `cho` changed with no event (`Utopia Sprawl`, `True-Name`, `Atraxa`, `Galvanic`) | 124 | 246 | 0 | `Chosen` un-emitted |
| `stack` length drift (duplicate `SpellRemovedFromStack` on exile) | 108 | 129 | 0 | `MagicStack.java:716–727` double fire |
| Fake `CardCounters(LEVEL)` on `Undercity` (0 actual counters) | 91 | 81 | 0 | `VentureEffect.java:129–131` |
| `PlayerCounters` (`amount` is new total, not delta) | 87 | 74 | 0 | `GameEventPlayerCounters` semantics |
| Aura/Equipment attached on ETB with no `CardAttached` | 83 | 108 | 6 | Engine skips event on ETB attach |
| Monarch changed with no event | 79 | 192 | 0 | `MonarchChanged` un-emitted |
| Face-down flip with no event | 11 | 8 | 59 | `FaceChanged` un-emitted |
| Initiative changed with no event | 13 | 36 | 0 | `InitiativeChanged` un-emitted |
| Controller changed in place with no event (`Wishclaw`, `Ocelot`) | 12 | 32 | 0 | `ControllerChanged` un-emitted |
| Existing permanent tapped/untapped without event (blink / `V2Bus`) | 24 | 18 | 0 | `TappedDirect` un-emitted |
| Spell copies / tokens created or moved (`Zone` only, no `CardChangeZone`) | 51 | 59 | 0 | `Zone` is `history: false` |

---

### Table 3 — Recorded Heuristic (`rec`) vs. Model Seat (`served` / `fd`) Parity [C]
*(Non-forced, non-skip decisions; `srv:stood` = model decisions whose action stood.)*

| Callback / Surface | Task | `rec` (240g, 2 seats) | `srv:model` (all / stood) | `fd:model` (24g) | Network Never Sees in `rec` [C][I] |
|---|---|---:|---:|---:|---|
| `chooseSpellAbilityToPlay` | `priority` | 89,636 (85.9% pass) | 16,020 / 11,916 (40.1% pass) | 980 | `trunc:closed_whole` (237), `att>0` replays |
| `payManaCost:source` | `pay` | **0** *(42,407 unwritten)* | **4,763** / 3,892 | **275** | Entire mana payment surface, `mana` symbols, `need`, `out` |
| `chooseTargetsFor:target` | `target` | **0** | **2,261** / 862 | **44** | Entire targeting surface, `out` (553) |
| `announceRequirements` | `announce` | **0** | **751** / 71 | **1** | All X announcements, `out` (135), `x:*` trunc |
| `getCostDecisionMaker:*` | `cost` | **0** | **185** / 161 | **0** | Tap/Exile/Sac/Discard/Return/CollectEvidence costs, `cond.whole` |
| `chooseCardsForZoneChange` | `zone_set` | **0** | **47** / 47 | **1** | Multi-card zone search (`ChangeZoneEffect` `isAI()` split) |
| `specifyManaCombo` | `pay` | **0** | **33** / 33 | **0** | Multi-mana combo distribution |
| `chooseColorAllowColorless` | `color` | **0** | **19** / 19 | **0** | Colorless-allowing color picks, `par` (17) |
| `chooseTargetsFor:divide` | `divide` | **0** | **10** / 0 | **0** | Divided damage/counters |
| `chooseNewTargetsFor:*` | `target` | **0** | **11** / 11 | **0** | Redirecting spell/ability targets |
| `declareAttackers:defender` | `attack_defender` | 197 *(100% leaked)* | 15 / 15 *(0% leaked)* | 0 | Clean `obs` without `obs.ents[subj].atk` answer |
| `declareBlockers:blocker` | `block` | 1,401 *(55.2% `ci>0` leaked)* | 330 / 322 *(0% own-leak)* | 77 | Clean `obs`, true `max` for multi-blockers |
| `chooseSingleEntityForEffect` | `entity_one` | 596 *(173 double-rec)* | 30 / 30 *(0 double-rec)* | 3 | Clean non-duplicated asks |
| `payCostToPreventEffect` | `unless_cost` | 788 *(0 `need`, 62.6% no)* | 235 / 231 *(26 `need`, 50.6% no)* | 0 | `need` tokens, `cannot_pay`-filtered distribution |
| `chooseColor` | `color` | 143 *(0 `par`)* | 398 / 373 *(908 all `par`)* | 20 | In-payment `par`/`paying` context |
| `out` / `par` / `need` / `trunc` fields | all | **0 / 0 / 0 / 0** | **779 / 971 / 7,078 / 254** | **16 / 56 / 379 / 1** | Refusal memory, nested payment context, truncation markers |

---

### Tier 2 — Python-Only Fixes (Before Build 3 Training / Build 4 Serving)

#### 9. Unlearnable arbitrary view-order supervision on teacher `set` answers *[Python]*
[`sources.py:152`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/sources.py#L152) sorts teacher `set` `picks` by view index (lexicographic JSON order of randomized aliases), and [`batch.py:106`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/batch.py#L106)/[`net.py:240–252`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/net.py#L240-L252) supervise each autoregressive step with 1-hot CE on `picks[step]`—even though `V2Net` has **no positional encoding** and option order is unobservable [R]. This corrupts **1,413 / 5,847 (24.2%)** of `set` decisions in `rec` (**4,686** decoder steps: `attack` 1,019, `delve` 65, `entity_set` 65, `scry` 57, `mode` 53, `tuck` 44, `convoke` 18) and **1,290 / 4,986 (25.9%)** in `served` [C]. Replacing 1-hot CE with order-invariant target-set log-sum-exp (or multi-label loss over remaining unpicked targets) fixes this in Python alone [I].

#### 10. `encode.py:447` omits commander index `k` on `player.cmd[]` *[Python]*
[`encode.py:447–448`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/encode.py#L447-L448) encodes `player.cmd[]` as an unindexed bag while `player.cmdcast.0/.1` and `player.cdmg.p*.0/.1` index by `k` [R]. With two commanders (**93 Partner/Background cards across 38/178 = 21.3% of precon decks** [C]), the network cannot tell which commander corresponds to index 0 vs 1.

#### 11. `store.PENDING_CTX` omits `"face"` (and `need`/`cond`/`trunc`/`min`/`max`/`lo`/`hi`) *[Python]*
[`store.py:PENDING_CTX`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/store.py) drops `"face"` **73 times** in 24 `fd` games, so inner payment/target asks of a face-down cast see only `FACE_DOWN_KEY` in `pending` without knowing which hidden card is being cast [R][C].

#### 12. `sources.py` / `train.py` never filter `trunc` positions *[Python]*
[`v2-interface.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-interface.md) (v6 pt 1) states `trunc` marks truncated menus so Build 2 can leave them out [R]. Neither [`sources.py`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/sources.py) nor [`train.py`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/train.py) checks `trunc`, training on all **209** `closed_whole` + **18** `number_cut` asks in `served` [R][C].

#### 13. Frame-to-tensor encoder collisions, vocabulary splits, `Shown` overflow, and unread fields *[Python]*

### Table 4 — Frame-to-Tensor Audit (`anvil/v2/`) [R][C]

| Issue Category | Specific Mechanism & Location | Impact / 504-Game Count [C] |
|---|---|---|
| **Unlike -> same encoding** | [`encode.py:431–442`](file:///home/tyrathalis/Everything/Projects/Anvil/anvil/v2/encode.py#L431-L442): `ask.out` sums per-option exclusion counts, collapsing `[[0,1],[2,3]]` == `[[0,2],[1,3]]` in trunk inputs (decoder mask stays exact). `encode.py:447`: unindexed `player.cmd[]`. | Collapses excluded pair structure; breaks Partner `cdmg`/tax |
| **Like -> different encoding** | `card.cho.nam[]` hashed as `SYM`, not `CARD` table (`encode.py:126, 287`); colors split across 4 vocabularies (`card.col`: `'B'`, `card.cho.col`: `'black'`, `opt.color`/`opt.mana`: separate spaces, `ev.ManaPool`: `'BLACK'`); knowing-seat face-down ability moved to `*.face.ak` with `*.ak="face_down"`. | Prevents weight sharing across card names, colors, and face-down abilities |
| **Clipped / shared / dropped** | `Shown` library dumps put ~90 cards into 1 event token -> `LIST_INDEX_MAX=32` collision & absent-ref drops. Numbers >2^24 lose low bits in float32 `leaf_num` (candidate decoder unaffected). | **1,190,394** `served` / **1,578,980** `rec` `list_place_shared`; **1,952,442** / **2,663,666** `reference_not_in_observation` (91% from `Shown.cards[]`) |
| **Outside-table misses** | Tokens, emblems, effects, dungeons missing from `names`; delayed triggers, Monarch/Initiative, Ugin-grants, backside triggers missing from `abilities`. | Names: **3.13%** `served` / **3.71%** `rec`; Abilities: **4.69%** / **6.04%** |
| **Written, never read** | `dec.abil`, `card.ordv` (never emitted), `ret.try` (unused by `sources`), `mark.fail`/`closed`, `game.stops`/`handover`, and **50 `history: false` event kinds** sent over gRPC wire and discarded. | ~64% of event bytes are wire waste; `dec.abil` dead metadata |

---

## Audit of Existing Checks & Single Most Valuable Missing Check

- **[`scripts/v2_frame_check.py`](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/v2_frame_check.py) [R]:** Verifies schema, `SeatView` refusal-freedom, hidden-card swap invariance, basic visibility disclosure, and `end` accounting. It **cannot catch**: (a) label leakage through *public* `obs` fields (`atk`/`blk`), (b) state-vs-event delta disagreements (planned in [`v2-contracts.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-contracts.md) §3.2.8, never implemented), (c) `rec`-vs-`served` menu/shape/ordering parity, (d) MTG rules legality of menus/events (`Combo`, Pawprint, MDFC `ty`, self-blocks, dungeon room), or (e) precon-pool `OverLimit`.
- **[`scripts/v2_reader_check.py`](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/v2_reader_check.py) [R]:** Mutates single fields *after* `SeatReader` builds `Position`, so it never sees `PENDING_CTX` dropping `"face"`, `sources.py` keeping `trunc`, unindexed `player.cmd[]`, or combinatorial `out` collisions.
- **Forge [`V2*Test.java`](file:///home/tyrathalis/Everything/Projects/forge/forge-gui-desktop/src/test/java/forge/ai/anvil/) (34 test files) [R]:** Strong on payment bounds, refusal exclusions, undo marks, and wire framing, but [`V2NamePileTest`](file:///home/tyrathalis/Everything/Projects/forge/forge-gui-desktop/src/test/java/forge/ai/anvil/V2NamePileTest.java) uses a 6-card toy pool and explicitly blesses peeking `V2Recorder.chooseCardName`; [`V2FaceDownTest`](file:///home/tyrathalis/Everything/Projects/forge/forge-gui-desktop/src/test/java/forge/ai/anvil/V2FaceDownTest.java) greps raw Java strings without running Python `SeatReader`; and no test covers `V2Recorder` combat `obs` snapshots, MDFC/DFC `changed(c)`, `Amount>=2` `Combo` multi-pip casts, Lure + multi-blocker, Flagbearer + multi-target, Pawprint, `ChooseSourceEffect`, `CostForage`, or the 14 unoverridden `V2Base` callbacks.

**Single most valuable missing check [I]:** A **cross-controller parity & causality check** that (1) replays each recorded heuristic ask through `V2Controller`'s ask builder on the exact pre-decision game state and asserts identical `(cb, step, form, min, max, need, obs)` and that `RET` precedes any resolution `EV`, catching Findings 1, 2, and peeking/parity bugs in one sweep; paired with (2) implementing [`v2-contracts.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/v2-contracts.md) §3.2.8's state-vs-events delta checker and a precon-pool (`869c95f1`) encoder token-budget stress test.

---

## What Was Checked and Found Sound

- **Undo state fidelity [C]:** Post-undo `obs` equals action-open `obs` in **4,448 / 4,448 (100.0%)** undos across all 504 games (0 field differences).
- **Core event fidelity [C]:** Life (`PlayerLivesChanged`), lands played (`LandPlayed`/`TurnBegan`), phasing (`CardPhased`), and day/night (`DayTimeChanged`) have **0 disagreements** across 293,979 deltas.
- **Face-down privacy & `SeatView` hygiene [C]:** `know_limbo = 0` across all 504 games; face-down stack spells mask `n` and isolate `face.ak` under `see`; zero engine-id or lobby-name leaks reach `SeatView`.
- **RL/training math & unstood filtering [R][C]:** `sources.vtrace`, `decision_log_ratio`, `decode.act` multi-level `logp` summation, `train._mu` off-policy ratio, and `Position.unstood` filtering (0 undone/rolled-back/redone/dropped rows in `GameRecord.decisions`, including `store.py:249`'s `dead_end` fix) are algebraically sound.
- **Core MTG mechanics in replayed games [C]:** Commander tax/`cdmg`, lifelink, first strike, trample damage bounds, Emrakul cast-vs-put trigger, `Oliphaunt` 0-target removal, `Rakshasa's Bargain` 2-brid exclusion, `Tithe Taker` cycling tax, `Fury` partial-target resolution, `O-202` simultaneous trigger ordering, and `Brainsurge`/`Preordain` top-of-library tracking all worked cleanly.

---

## Comparison with Earlier Reviews in `docs/ops/` (Pre-Freeze `1b00e8a`)

After completing and saving all findings above, I compared them against the earlier reviews in [`docs/ops/`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/) through `2026-12-22` (`opus-v2-interface-v3`, `opus-v2-build2`, `opus/neon-v5-built`, `gpt/neon-v6-built`, `gpt/neon/opus-v6-fixes`, `opus-audit-attribution`, `opus-audit-sets`, `opus-v6s-fixes`, `opus-v6s-results`; excluding the concurrent `2026-12-23` peer review) [R]. Major earlier findings—notably `O-181` prefix exclusion, `O-188` tripwire, `O-190` face-down P/T & leaks, `O-195` `drop` marks, `O-202` trigger order, `O-193` `dead_end` redo (`store.py:249`), and `O-197` core payment bounds—are verified fixed [R][C]. **I hold the following earlier findings to be still open at `1b00e8a` / `5825f70ebc`:**

### Table 5 — Earlier `docs/ops/` Findings Still Open [R][C]

| Earlier Review | Finding Still Open at `1b00e8a` / `5825f70ebc` | Verified Status Today |
|---|---|---|
| [`opus-v2-interface-v3-review-2026-12-16.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/opus-v2-interface-v3-review-2026-12-16.md) | `O-122` tracker defects: dying tokens hidden (`see: []`) in `CardChangeZone` & revealed library-to-hand/library tracking losses | **Open [C]:** 787 hidden dying tokens; 2,010 owner-blind library obs (Finding 7) |
| [`opus-v2-build2-review-2026-12-17.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/opus-v2-build2-review-2026-12-17.md) | Bag collision on unindexed list fields (`player.cmd[]` vs indexed `cdmg`); float32 `leaf_num` precision >2^24; `_sym` JSON type collisions (`True`/`"True"`) | **Open [R]:** `cdmg` was indexed, `player.cmd[]` was missed (`encode.py:447`, Finding 10); `_sym`/float32 unchanged |
| [`neon-v5-built-review-2026-12-20.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/neon-v5-built-review-2026-12-20.md) | `V2Targets.select` drops `filter` on stack-only targeters ([`V2Targets.java:142`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Targets.java#L142)); `chooseCardName` ignores `valid`; 14 unoverridden `V2Base` callbacks; `V2Opt.plainTap` hides floating mana | **Open [R]:** all four remain verbatim in `5825f70ebc` (Finding 8) |
| [`gpt-v6-fixes-review-2026-12-21.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/gpt-v6-fixes-review-2026-12-21.md) & [`neon-v6-fixes-review-2026-12-21.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/neon-v6-fixes-review-2026-12-21.md) | [`GameCopier.java:402`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/simulation/GameCopier.java#L402) retains `V2LobbyPlayer` in simulation clones (`instanceof LobbyPlayerAi`); `ChangeZoneEffect.allowMultiSelect` splits `rec` (`zone_one`) vs `served` (`zone_set`); `V2Judge` shares `V2Pay`/`V2Opt` enumeration; `v2_frame_check.py` runs `encoded_input` only on base swap | **Open [R][C]:** all four confirmed in `5825f70ebc` / `1b00e8a` |
| [`opus-audit-attribution-review-2026-12-21.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/opus-audit-attribution-review-2026-12-21.md) & [`opus-audit-sets-review-2026-12-22.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/opus-audit-sets-review-2026-12-22.md) | Judge misses cuts that matter by side-effect/cost rather than mana on cost (`Phyrexian Tower`), misses anything shared with `V2Pay`/`V2Opt`, and reports no distinct counter for sampled big-tree refusals (`Organic Extinction`) | **Open [R]:** structural limits of shared-code `V2Judge` remain |
| [`opus-v6s-fixes-review-2026-12-22.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/opus-v6s-fixes-review-2026-12-22.md) & [`opus-v6s-results-review-2026-12-22.md`](file:///home/tyrathalis/Everything/Projects/Anvil/docs/ops/opus-v6s-fixes-review-2026-12-22.md) | [`V2Excl.java:140`](file:///home/tyrathalis/Everything/Projects/forge/forge-ai/src/main/java/forge/ai/anvil/V2Excl.java#L140) checks `if (inert)` without `|| injected`; `v2_frame_check.py` swap gap on open actions; `set_member`/`set_none`/`set_strands` cut kinds remain un-witnessed in proof runs (`fd` also exhibits 35.1% undo rate from `O-207`) | **Open [R][C]:** `V2Excl.java:140` still omits `injected`; `fd` has 376 undos / 980 priority asks |

None of Findings 1 (`atk`/`blk` future-label leakage on `V2Recorder`), 3 (67,800 MDFC/DFC mis-serializations), 4 (precon `chooseCardName` `OverLimit`), 5 (multi-step resolution `pending` gap), 6 (dungeon `currentRoom` + fake `LEVEL`), 8 (`setManaExpressChoice` breaking `Combo` mana + `ChooseSourceEffect` dummy cards + Pawprint + Lure), 9 (unlearnable teacher `set` view-order supervision), or 11 (`PENDING_CTX` dropping `"face"`) were caught by the earlier reviews [R].
