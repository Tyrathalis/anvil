# GPT's review of the search's option-identity fix (2026-12-13)

**Doc status:** historical · an external review (Astra, through Codex with read-only command access), filed as received below the rule; the check table above it is the supervising session's.

The lookahead pilot's plan puts a fork fix before its generation ([v2-lookahead-pilot.md](../design/v2-lookahead-pilot.md), registry `O-085`): the search names an option by its host card and ability, not by its printed label. A helper built a first version in the worktree `../forge-optid` on the pin `2d10c8b369` (393 insertions and 71 deletions in five files, one new test class, uncommitted). The brief is `data/runs/gpt-2026-12-13-optid/brief.md`; the review ran 15:09 to 15:15. [Neon's review](neon-optid-review-2026-12-13.md) answers the same brief. The diff reviewed here is the first version; the revised one has its own confirming review.

## What this session checked

This session read the review in full and the hunks it cites. It recomputed nothing: every finding went to the helper as a fix, and the helper's report is the evidence that each was made. The confirming review and the session's own reading of the revised diff come before any commit.

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | `OptionId.resolve` matches host, label and ordinal and never the ability key, so two options of one host that print alike can be swapped or lost on a copy (`Card.mayPlay` is a hash map keyed on an id a copy mints fresh). | Read `SearchDirective.java`'s `resolve` in the first version: the key is carried and not compared. Neon found the same. | **Agreed.** Fix 1: the ordinal is within (host, label, key) and a conflicting key is never accepted. |
| 2 | `Pending.natural` accepts a candidate with a conflicting key when it is the only one, and takes the lowest index when several fit; the margin and the acting rule then rest on a guess. A test enshrines the lowest index with equal values. | Read the two branches and the test at `SearchOptionIdentityTest.java:327-350`. Neon found the same. | **Agreed.** Fix 2: a bridged pick is placed by reference; a pick that still fits several options keeps the natural play and is counted (`by: nat_ambiguous`). |
| 3 | `oi` is the index in the search's scan; the natural ask scans again, and nothing checks that the two lists agree. | Read: two calls of `AnvilOptions.priorityOptions` on one state. | **Agreed.** Fix 3: the row carries a count of mismatches between the two lists. |
| 4 | An identity failure has no reason on some row forms, and a void on roll 0 suppresses roll 1 though a host on top of a library can be absent after one shuffle and present after another. | Read the void-skip path; the rate is not measured. | **Agreed.** Fix 4: a reason on every form, later rolls still run after an identity void, no rescue copy for one. |
| 5 | The `-replay` certifier's copy records gain one Java stack depth through a new forwarding overload. | Not checked by this session. | **Taken.** Fix 6: the certifier calls the copy body directly. |
| — | Parse guards on the tape's seventh field; a null-safe label comparison; a stale comment in `AbilityKey`. | Read. | **Taken.** Fix 5. |
| — | No test executes `doSearch`, the expansion or the deep round. | The helper's own report said so. | **Agreed.** Fix 7: a monitor-level test and a live tape. |
| — | No change to a game without `-search` was found. | The 500-game proof against `run-20261210-fb-pair` is the check; it runs on the revised jar. | Pending the proof. |
| — | Python readers that match by label (`search_rank_split.py`, `prio_calibration.py`, `alloc_fit.py`, `search_distill.py`, `rl.py` and others) are untouched. | Not checked. | Not a blocker for a priority-only generation; the pilot's own join reads the identity fields. |

---

**Verdict — commit after named fixes, then run the proof and searched smoke before moving the pin.** My assessment from the code is that the patch fixes the principal O-085 failure, including the five-land example, and carries the intended candidate through every live search path I traced. I would keep its architecture. I would first close two remaining ways to credit the wrong ability on the right card, make unresolved identities consistently observable, and check the search-to-decision alignment in the smoke. I would also update the Python readers used for the pilot before trusting their results. I found no apparent change to ordinary, unsearched generation.

I reviewed the working tree on `search-option-identity` at `2d10c8b369`. **Read** below means observed in source or documentation. **Inferred** means a consequence of that code, including hypothetical counterexamples. I did not execute the Java or Python code.

## Findings, in order of importance

### Defects

#### 1. High — The ordinal can silently select a different ability on the same host

**Read —** `SearchDirective.java:93–129`, `AnvilRun.java:2505–2517`, `PlayerControllerAnvil.java:469–487`.

`OptionId.of()` computes the ordinal over the full scan, correctly including options subsequently filtered from search. But `resolve()` checks only the host, truncated label and ordinal. It never compares the ability key it already possesses.

There is no corresponding guarantee in the option builder that the membership or order of a host's same-label group survives copying.

- `ComputerUtilAbility.java:104–159` expands alternative costs, prioritizes some before the original and asks the controller to select optional costs.
- `GameActionUtil.java:310–331,537–568` can change a spell's flashback cost, keyword or optional costs without changing its display description.
- `AnvilOptions.java:323–359` applies legality, failed-cast memory and payability filters independently to the resulting abilities.
- `Card.java:177,3815–3822` enumerates play permissions from a hash map. Its `StaticAbility` keys hash by an instance ID (`StaticAbility.java:54–76,248`), which is a different identity from the preserved card ID.
- `GameCopier.java:532–557,617–646` rebuilds ordinary paper cards and copies additional changed characteristics selectively.

**Inferred —** Consider a searched group on host 17.

| Scan | Ordinal 0 | Ordinal 1 |
|---|---|---|
| Mainline | Ability A, key `aa` | Ability B, key `bb` |
| Copy | Ability B, key `bb` | Absent |

Both abilities have the same display label. Searching A forces B. Searching B voids even though B exists. An insertion or permutation has the analogous problem.

This is a counterexample to the resolver's guarantee, independent of whether this exact board occurs in the pilot. A changed optional-cost choice can even replace a *singleton* with a differently keyed singleton.

**Fix —** Use `ak` as a validation and disambiguation field during resolution. Prefer a unique matching key within the host-and-label group. Reject conflicting keys. Where keys still collide, use a stable variant discriminator or conservatively void if equivalence cannot be established. Preserve the necessary discriminator on new tape entries too.

`AbilityKey` is useful here because it includes keywords, alternative costs, optional costs, script parameters and full description (`AbilityKey.java:79–143`). It is not a proof of complete equivalence. It does not explicitly encode every face, effective cost or granting source, and deliberately strips some runtime distinctions.

#### 2. High — Ambiguous natural picks can change the acting decision

**Read —** `SearchDirective.java:539–585,628–641,674–678,718–745`; `PlayerControllerAnvil.java:354–379`.

The natural matcher correctly handles a freshly constructed ability in the common case. But it also does the following.

- Accepts a unique host-and-label candidate even when its non-null `ak` disagrees with the pick's.
- Accepts the lowest index when several candidates remain indistinguishable.
- Searches only the retained candidates, so filtering or a cap can turn ambiguity into apparent uniqueness.

The resulting index drives the margin, deep-round membership, sampled-natural shortcut and possible surface arm.

**Inferred —** Suppose indistinguishable candidates have values 0.40 and 0.70, and the second is natural. At the proposed 0.10 bar the correct margin is zero. Taking the first gives 0.30 and activates search. The reverse error can suppress a justified intervention. A sampled first candidate can also be reported as `search_nat` while the controller returns the second.

**Fix —** For bridged picks, retain the actual realized ability's position in the original natural ask, before veto removals, and map that position through a verified correspondence with the search scan. Use the realized ability, since a host-level plan can realize a sibling. For an independently built heuristic pick or an unresolved correspondence, require a unique compatible match. Otherwise retain natural play, count the ambiguity and do not compute a margin or arm a surface from a guessed index.

The new test at `SearchOptionIdentityTest.java:327–350` currently enshrines the lowest-index choice with equal values. Change it to exercise unequal values.

#### 3. Medium — `oi` is not guaranteed to be the natural ask's index

**Read —** `AnvilRun.java:1893–1901,2484–2517,2545–2554`; `PlayerControllerAnvil.java:557–559,677–704,780–787`; `AnvilOptions.java:155–172,272–305`.

`oi` is precisely the zero-based index in the monitor's unfiltered scan. The allocation path supplies that scan to `doSearch`. The natural controller subsequently calls `priorityOptions()` again. The optional mask cache is off by default. A veto re-ask can further shrink the list.

**Inferred —** The two initial scans should ordinarily agree, especially for ordinary hand lands. They are independent materializations. The implementation neither verifies their equality nor records a mapping if they differ. Consequently, the stronger promise in `docs/design/v2-lookahead-pilot.md:69` is unproven.

**Fix —** Compare the two lists on searched windows, at least in diagnostic mode, and count missing, reordered and conflicting entries. Prefer recording the verified natural decision sequence and index. At minimum, specify `oi` as the search-scan index and reject mismatches in the Python join. Do not silently index a different ability.

#### 4. Medium — The unresolved-identity reason is incomplete, and the void-skip assumption deserves revisiting

**Read —** `SearchDirective.java:54–61,116–129,275–288`; `PlayerControllerAnvil.java:471–487`; `AnvilRun.java:504–507,2572–2579,2589–2611`.

The code distinguishes two failures.

| Failure | Copy | Mainline |
|---|---|---|
| Label exists, host or ordinal missing | `void`, `id_unresolved` | `act_void`, `id_unresolved` |
| Label absent altogether | `void`, no reason | `act_void`, `no_option` |

The new test explicitly expects the second copy behavior at `SearchOptionIdentityTest.java:380–385`. Only the first roll's reason is serialized as `vr`. Expansion and deep rows do not serialize the reason.

**Inferred —** The patch does fail closed in both cases. It does not satisfy the stated universal `id_unresolved` contract. A census of that reason alone will undercount identity failures.

There is a related pre-existing assumption. With the default void skip, a roll-zero void suppresses roll one. A playable library-top card can be absent after one shuffle and present after another. This invalidates the deterministic-absence rationale at `AnvilRun.java:1722–1726` for that class of void.

**Fix —** Give every failed identity resolution a consistent reason, optionally retaining `no_label` as a detail. For roll-dependent identity failures, retry later rolls or document and measure their exclusion. This matters to the proposed two-roll generation. It does not require changing how all existing veto classes are handled.

#### 5. Medium — Python compatibility is syntactic, while several calculations remain label-based

**Read —** These are existing Anvil-side limitations, outside the Forge diff.

| Reader | Evidence | Consequence for new rows |
|---|---|---|
| `anvil/store/trajectories.py:232–257,709–736` | Stores complete dictionaries and reads them back | Preserves new fields |
| `anvil/training/search_join.py:64–174,208–231` | Ordered label-prefix alignment and label-based forced anchors | Does not validate identity |
| `anvil/training/rl.py:614–628` | Calls that matcher and passes the acted label to `forced_after` | Inherits its limitations |
| `anvil/training/search_distill.py:96–153` | Independent label alignment | Same risk |
| `scripts/search_rank_split.py:100–108,116–125` | Uses `labels.index(nat)` | Picks the first duplicate |
| `scripts/prio_calibration.py:70–91,161–186` | Discards identity fields and matches natural by label | Loses the information needed by paired reads |
| `scripts/search_smoke_read.py:57–73` | Dictionary of values keyed by label | Overwrites earlier lands |
| `scripts/void_rescue_read.py:108–113` | First valued match on natural label | Can use another option's value |
| `scripts/alloc_fit.py:80–89` | Label multiset matching | Cannot establish host correspondence |

**Inferred —** Ordered alignment can correctly match repeated labels when the lists agree. It cannot detect substitution or permutation within a repeated label. The rank and smoke readers can produce wrong margins even on perfectly formed new rows.

**Fix —** Introduce a shared identity-aware matching path for new rows, retaining the old path for historical rows. Update the calibration loader as well as its consumers. The pilot's allocation-sequence join remains important because option identity does not by itself establish window identity.

### Preferences and out-of-scope observations

- **Read —** `AbilityKey.java:37` still says nothing on the game path reads a key. `SearchDirective.Pending.natural()` now does. Update the comment.
- **Read —** The untracked test duplicates determinization at `SearchOptionIdentityTest.java:128–154`. **Recommendation —** Share the production helper in a future test to prevent drift.
- **Read —** `AnvilRun.java:2052–2066` retains an additional forwarding overload for the separate certifier. **Recommendation —** Remove it if preserving that mode's exact recorded stack depths is important.

## Answers to the eight questions

### 1. Is the option forced the one indexed?

**Read —** The candidate plumbing is correct throughout the live search.

| Path | Source | Assessment |
|---|---|---|
| Candidate construction | `AnvilRun.java:2498–2518,2677–2692` | IDs computed before mana filtering and cap. Pass is a separate null entry. Candidate arrays stay aligned. |
| First ply | `AnvilRun.java:2539–2541,2582–2583,2096`; `SearchDirective.java:265–295` | Pass or identity-resolved singleton |
| Void rescue | `AnvilRun.java:2612–2633`; `PlayerControllerAnvil.java:660–670,832–845` | Same identity and roll-zero seed, heuristic planner, separate diagnostic value |
| Surface and payment | `AnvilRun.java:2252–2260,2311–2328,2648–2653` | Uses original candidate index after sorting. Reuses the correct first-ply value or reruns that identity. |
| Deep round | `AnvilRun.java:2391–2417,2687–2692` | Uses the original candidate index both with and without a directed answer |
| Mainline | `PlayerControllerAnvil.java:381–404,469–507` | Resolves the sampled identity against another scan. Failed resolution returns to natural play. |
| Answer-tape replay | `PlayerControllerAnvil.java:326–352`; `AnswerTape.java:226–268` | Reconstructs the recorded host, label and ordinal. Old entries retain the old matching behavior. |

**Read —** `PlayerControllerAnvil.java:928–940` and `CastPlanRealizer.java:60–137` show that even a host-level forced plan gets only the selected singleton. The planner cannot climb to a different sibling absent from that list.

**Inferred —** This fixes cross-host collisions. I found no indexing error introduced by sorting, filtering, pass insertion, capped candidates or expansion. The remaining resolver defect is finding the wrong same-host variant before that singleton is constructed.

Specific cases follow.

- **Determination and top cards. Read —** `GameCopier.java:353,376–398,532–568` preserves card IDs in the ordinary copy paths. `AnvilRun.java:2701–2722` shuffles every library and resamples other players' hands. `ComputerUtilAbility.java:43–85` scans library tops. **Inferred —** A different top card cannot steal the original host's identity. The intended option can disappear legitimately. ID alone does not certify the same zone, face or permission.
- **Same-name hand cards. Read —** Deduplication actually lives in `ComputerUtilCard.java:2445–2464`. It retains the first matching owner/name hand representative for ordinary duplicates, with a perpetual-card exception. `AnvilOptions.java:370–382` obtains land drops through a separate, undeduplicated path. **Inferred —** All five test lands remain distinguishable. A deduplicated spell cannot be recovered by the new key if another representative survives a rescan. Voiding is safer than substituting.
- **Split, adventure and modal double-faced cards. Read —** `CardState.java:491–535`, `Card.java:7513–7565`, `LandAbility.java:79–102` enumerate split faces, secondary spells and modal backs. Modal land labels include the face name. **Inferred —** Distinct labels work. Equal 60-character prefixes remain dependent on sibling ordering.
- **Flashback and costs. Read —** `GameActionUtil.java:183–194,310–331,537–589` and `ComputerUtilAbility.java:104–159` construct variants, including the Promise Gift exception that can retain both forms. `Census.java:252–257` truncates at 60 characters. **Inferred —** These are genuine reasons to validate the variant key, even though I did not establish their frequency in the pilot.
- **Land plus ability. Inferred —** Normally distinct labels and a singleton forced ask suffice. A natural host-level plan may select a different sibling, so its realized ability is the right input to natural matching.
- **Copy-only options. Inferred —** They cannot become independent search candidates. They can disturb an ordinal in an existing same-host group. Extra options on unrelated hosts do not disturb the identity.

### 2. Is the natural pick correct?

**Read —** `OptionId.ofPick()` at `SearchDirective.java:107–111` avoids Java reference equality. The controller uses the returned ability, including the result of host-level realization. That is the right direction.

`nat_amb` counts the remaining same-host, same-label matches after any successful key narrowing. If multiple candidates share the picked key, it counts those. If no key distinguishes them, it counts the whole group. It is emitted only above one.

**Inferred —** It is adequate telemetry for detected ambiguity. It does not cover a conflicting singleton, an excluded sibling, a mislabeled copy value or a silently reordered scan. Taking the lowest candidate is unsafe for the margin unless equal values and equivalent downstream choices have independently been established.

### 3. Does any game without `-search` change?

**Read —** `AnvilRun.java:1164–1178` installs the monitor only under search. `PlayerControllerAnvil.java:326–336` returns along the existing path when there is neither a pending record nor a taped verdict. The new `peek`, identity construction, matching and row completion are not reached on ordinary unsearched generation.

**Inferred —** I expect unchanged gameplay, RNG draws, option iteration order, observation records and census content for ordinary flag-off games. The new ordinal map is never iterated to determine option order.

There are two qualifications to the literal claim that *every* game without `-search` executes exactly the old code.

- **Read —** The separate `-replay` certifier now passes through the additional `runCopy` forwarding method at `AnvilRun.java:2052–2066,2934–2936`. `Census.java:189` and `Obs.java:840` record Java call-stack depth. **Inferred —** Copy records in this mode can have a depth increased by one.
- **Read —** A `ReplayBridge` consuming a search verdict executes the changed tape path at `PlayerControllerAnvil.java:332–343`, independently of whether a pending monitor record exists.

Neither qualification affects the ordinary 500-game flag-off comparison described in the brief.

### 4. What else changes in searched games?

**Read —**

- The ordinal computation and key derivation introduce no explicit random draw. The game scan retains `withScratchRng` and its `finally` restoration (`AnvilOptions.java:262–274`).
- Copy seed derivation and restoration remain in `AnvilRun.java:2082–2103,2175–2194`. The private acting sample remains in `SearchDirective.java:484–514`.
- `AbilityKey.peek()` does populate the shared key cache through `key()` but does not register an ability with the observation session (`AbilityKey.java:239–258,286–310`).
- The patch renders and hashes all scanned abilities, including subsequently excluded mana abilities, before the copy RNG snapshot (`AnvilRun.java:2498–2518`).
- The ordinary leak comparison surrounds the first ply and expansion, ending at `AnvilRun.java:2662–2664`. The later deep round takes its own RNG snapshot. The leak comparison is an observed-state comparison, using `Obs.stateJson()`.

**Inferred —** I found no new direct engine mutation or game-RNG consumption in the identity operations. The new hashes, allocations and extra rendering cost time. Different forced plays can naturally change the number of asks, voids, skips, rescues, expansions, later RNG draws and trajectories. Correcting the natural baseline also changes whether search acts at all.

The existing watchdogs (`AnvilRun.java:1195–1202,2113–2119`) make wall-time effects possible. A clean leak tally cannot establish RNG neutrality, identical AI memory, identical option scans or absence of all hidden-state changes. The default window comparison also finishes before the deep round. I would retain the existing zero-leak expectation and inspect timeouts in the smoke.

### 5. Are the row and tape sufficient?

**Read —** `Obs.java:748–757,1282–1293` emits the same host ID and canonical key basis, with a 120-character `sa`. The search label is its 60-character counterpart. The decision's `kind` and `x` remain available from the matched decision option. Search-option `kind` is already the array of rollout outcomes.

**Inferred —** `e`, `ak` and a verified `oi` are sufficient for the intended positional join in normal windows. The Python reader should check bounds, host, compatible key and render prefix before accepting the position. It must then apply the existing encoder grouping (`anvil/encoder/transform.py:285–295,389–401`, `anvil/bridge/featurize.py:325–349`). Two identical Forest entities can still be one network candidate. Distinct host IDs in search do not guarantee distinct network candidates.

**Read —** `SearchDirective.java:788–835` omits `nat_o` on pass, omits acted identity on pass and `act_void`, and emits acted identity when a sample equals a non-pass natural pick. Readers should treat natural pass as candidate zero and distinguish a missing natural candidate from pass. `act_o` remains the attempted sample on `act_void`.

**Read —** `ReplayBridge.java:84–93` preserves trailing empty tab fields. `scripts/tape_replay.py:54–64,216–221` carries answer lines through verbatim. The optional seventh field works with and without a surface arm, and old lines parse with no identity.

**Inferred —** Backward reading works. Old Forge code reading a new tape cannot be relied upon to honor the identity. The current tape also cannot validate a changed same-host variant because it omits `ak`.

The other search-row readers I found include `build2_read.py`, `build3_label_read.py`, `act_smoke_read.py`, `alloc_smoke_read.py`, both deep readers, `surface_smoke_read.py`, `pay_calibration.py`, `pay_distill.py` and `surface_distill.py`. Their field-based parsing appears compatible with additive metadata. The specific identity-sensitive failures are listed in finding 5.

### 6. What do the ten tests establish?

**Read —** The untracked file is actually `forge-gui-desktop/src/test/java/forge/ai/anvil/SearchOptionIdentityTest.java`.

| Test lines | What the assertions cover |
|---|---|
| 189–217 | Five distinct land hosts, two identical-label Looters, scan index and one key comparison |
| 219–250 | Per-option copied host and singleton bridged realization across three determinizations |
| 252–263 | Reproduction of legacy first-label behavior |
| 265–294 | Each indexed mainline host forced from a natural pass, with acted metadata |
| 296–325 | Third-land natural match, legacy comparison and absent natural host |
| 327–350 | Synthetic same-host key narrowing and ambiguity counts |
| 352–387 | Missing copy host, missing ordinal and completely absent label |
| 389–406 | Mainline unresolved identity, `act_void` and natural fallback |
| 408–431 | New and old tape serialization, arm and no-arm forms |
| 446–465 | Actual replay-controller selection of the third land versus legacy first land |

**Inferred —** This is good coverage of the principal host collision. The board deliberately has ordinal zero throughout. No test successfully resolves a real second same-label ability on one host. The tests construct `Pending` manually, duplicate determinization and use a stub bridge. I found no direct test invocation of the production monitor rounds. Existing `SearchActTest.java:273–304` provides a synthetic deep runner.

**Three cheapest additional checks, recommended in this order**

1. **Resolver and margin fixtures.** Use two same-host, same-label abilities with different keys. Reverse them, remove the preceding sibling, insert another, and change a singleton's key. Test unequal natural values, an unvalued sibling, and a filtered or capped sibling. Require the intended variant or a counted refusal.
2. **One monitor-level fixture.** Use the existing stub bridge with a mana option preceding repeated land labels. Exercise the real priority event, filtering, row construction and natural decision. Include a missing playable library top if practical. Check the actual copy-side singleton, not just the emitted candidate metadata.
3. **Small priority-only searched smoke with labels, observation and census.** With the proposed flags, assert the following.
   - Every matched non-pass option has an in-range `oi`, matching decision `e`, compatible `ak` and corresponding `sa` prefix.
   - Repeated-land windows occur, including successful non-first-land interventions.
   - Every `applied:"act"` has `act_e == opts[act_o].e` and matching keys, independently corroborated by the forced decision and its returned ability.
   - Every identifiable non-pass natural pick agrees with `opts[nat_o]`. Recompute the margin from finite first-ply means, allowing for serialization rounding. Treat pass as zero-indexed.
   - Count all ambiguities, mismatches, identity voids, skips, unmatched windows, leaks, crashes and timeouts. Require zero silent mismatches.

**Inferred —** Equal land values alone are not evidence of failure. Conversely, distinct row metadata alone cannot prove the copy played its indexed ability. `act_e` describes the controller's returned ability before `PhaseHandler.java:1206–1229` executes it. The strongest smoke corroborates the decision and subsequent game state where available.

### 7. Do the two remaining label-based modes matter here?

**Read —** `AnvilRun.java:797–801` excludes `-replay` together with `-search`. The certifier uses its own label coordinate at `2909–2936`. Pair mode requires separate rollout/drill configuration and arms its own directive at `3475–3479`. Its filtering remains label-based at `PlayerControllerAnvil.java:570–589`.

**Inferred —** Neither is a blocker for the specified priority-only generation. Keep both as separately scoped work. Answer-tape replay is a different path and is relevant to this patch.

### 8. Final disposition

**Recommendation — commit after fixes**, in this order.

1. Validate the ability variant during force resolution, including new tape verdicts.
2. Eliminate guessed natural baselines and reject incompatible keys.
3. Verify search-scan versus natural-ask correspondence and make identity failures consistently countable.
4. Check the roll-dependent void-skip issue and update the Python readers used for the new generation.
5. Include the untracked test, add the focused regressions, then require the flag-off proof and searched smoke before moving the pin.

The first three belong in the Forge change. The reader work can land separately in Anvil.

**What I could not check —** Under the read-only limits, I did not build, compile, run tests, compare trace hashes, start a server, play games or measure throughput. I cannot establish the incidence of same-host variant drift, scan disagreement, ambiguity or roll-dependent absence in the actual pilot pool. The counterexamples above are source-derived risks, not measured failures. The working-tree diff passed `git diff --check`.