# Astra's review of v2's contracts, first draft (2026-12-15)

Brief: `data/runs/gpt-2026-12-15-v2-contracts/brief.md`. The commit reviewed is `dde4bb0` ([ADR-0141](../decisions/ADR-0141-outcome-contract.md) and [v2-contracts.md](../design/v2-contracts.md) as first drafted). The review ran from 18:58 to 19:08. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Four rollout sites take the winner from `isDraw()` and `getWinningLobbyPlayer()`, so a rollout the harness ended can be scored as a win for an arbitrary survivor | `AnvilRun.java:3376`, `:3555`, `:4407`, `:4615` read; ADR-0102's comment at `:1203` describes the same fault on the mainline, where it was fixed by the unique-winner rule | Holds in code. How often a rollout ends at a cap is not measured. The second draft of the ADR carries it |
| The search's own runner uses the unique-winner rule, scores a draw 0.5, and gives its clock's expiry the kind `timeout` with no value | `AnvilRun.java:2146-2166` read | Holds |
| A copy's window counter starts at zero, so a copy has a fresh window budget | `Game.java:1156` (a field initialised to 0, with no setter); the copier builds a new `Game` | Holds. The second draft asks that a copy inherit the remaining budget |
| More causes end a game than the draft's three: the loop guard, search leaves and voids, drill stops and replay horizons | `Census.java:153`, `PlayerControllerAnvil.java:592`, `:722`, `:919` read; on 29,998 read games 26 ended on the loop guard | Holds. The draft's "three ways" was wrong |
| The head to head averages the legs it has within a seed index and keeps an index with one leg | `scripts/h2h_read.py:99-129` read | Holds. The second draft says a pairing is complete or left out |
| `getSpellAbilities` removes an alternative cost when the base can be played, and the later method expands again; the final list is not established by those two methods | `ComputerUtilAbility.java:88-101` read (the comment says "exclude its AltCost") | Holds. The draft's "already so" is withdrawn; the build compares the list with the engine's own enumeration |
| The scorer's memory of earlier picks is a nonlinear projection of each pair, so a swap need not leave the same state | `anvil/policy/scorer.py:147-150`, `:215-218` read; the code's comment names the swap | Holds. The draft's statement was taken from Astra's review of 12-11 and is out of date; it is withdrawn |
| A record whose snapshot fails is written with a null observation, so the stale-record path is not the only one | `Obs.java:882-887` read | Holds |
| The outcome case cannot be written as an improved policy, since the current policy plus the step can be negative | Derivation: for a negative advantage and a small probability the sum falls under zero | Holds. The interface is restated as a direction on the scores |
| The engine's fit is a divergence to a target built from the frozen teacher, so its direction is the tilt plus an anchor to the teacher on every option, and the draft's form (a tilt of the current policy, zero off the searched options) is a different recipe | `anvil/training/lookahead_target.py:280-300` and `lookahead_loss.py` as the session's subagent read them; the source test's plan keeps the pilot's recipe | Holds. The second draft keeps the pilot's recipe and writes the anchor as the recipe's regulariser |
| The human cast path has more steps than the draft listed | Not rechecked line by line | Taken from the review, marked as its reading |
| `quietProbe` does not cover the auto-payer's writes to conversion state, `NumTimes`, delve state and the mana pool | Not rechecked | Taken from the review, marked as its reading; the interim mask is put to the user as a decision |
| The luck ledger assumes decisive games and complements seats | `anvil/ante/ledger.py:467` and `certify.py:257` skip non-decisive games (the session's inventory) | Holds for the skip. The complement is not rechecked. The ledger stays a decisive-only statistic, named, until it is certified again |
| Order of a thousand events a game | Arithmetic on the audit's 271 priority asks a seat | An estimate; the smoke measures it |

---

**ADR-0141 — agree after changes.** [I] Keep the seat scores and the comparison rule. Fix the classification of engine and harness stops, the rollout winner extraction, the meaning of a return, and the luck ledger. Make the clock rule conditional on an enforceable timing regime.

**v2-contracts — do not agree as written.** [I] The largest defect is §4.4. Its proposed common interface changes the engine source's gradient, contradicts the agreed source test and cannot represent its own outcome case as an improved policy. The bridge also needs a stronger legality and rollback contract, and the event record needs a different completeness test.

[R] I checked `main` at `dde4bb0` and Forge `master` at `a56adb3c27`. This was a read-only review. I did not run games, tests or builds, or consult the earlier independent reviews. [R] means read from code or documents, [C] derived or recomputed, [I] inference or recommendation. Traffic figures are the supplied audit's measurements.

## 1. Outcome

### Classification and scoring

| Replace | With |
|---|---|
| “The harness ends a game in three ways of its own” | [R] “The harness also ends games on a repeated-callback guard, `loop:<method>`, default 256 (`Census.java:115–154`). Search leaves, search voids, drill stops and replay horizons also use Forge's Draw mechanism. The stack has its own loop guard (`MagicStack:208`).” |
| “A finished game has exactly one end kind.” | [I] “Each scheduled game and completion has one adjudicated disposition. Record the initiating cause atomically, separately from Forge's result. Distinguish completed games, intentional nonterminal stops and invalid observations. For completed 1v1 games classify a valid rules result or named resource cap. Void failures, missing results and administrative skips. Reject inconsistent or unknown records.” |
| “Every `end` record carries the end kind” | [I] “Java records the cause, registered winners, counters and budgets. The harness reconciles it with worker failures, missing frames and GPU yield. Persist one authoritative outcome keyed by game or completion. Keep frame integrity separate.” |
| “no other file reads `status`, `winner`, `cap` or `draw_clock`” | [I] “Only outcome adapters interpret raw result fields. Producers, integrity checks and replay may transport or compare them. Generate or conformance-test Java's terminal scoring against the same versioned specification.” |

[R] `Obs.java:89–91` writes `obs_cap` on frame truncation. A game can continue. Worker deaths can produce only `skips.json`, and GPU overlap is determined afterwards in `orchestrator.py:565`. A watchdog can race a natural finish. A count cap must win classification over synthetic survivor wins, while a late watchdog must not overwrite a committed result. Team wins need a separate extension before multiplayer.

**The rollout defect is worse than merged draws.** [R] `AnvilRun:3376,3555,4407,4615` uses `isDraw()` and `getWinningLobbyPlayer()`. `Player.onGameOver:2484` awards surviving players wins. `GameOutcome:124,151` consequently can select one arbitrary winner on a forced draw. Search uses the unique-winner rule, but assigns its own clock expiry `timeout` with no value (`AnvilRun:2149–2164`). [I] Replace “the rollout labels merge the two” with “Reclassify every completion at origin. Existing aggregates cannot reliably recover either draws or winners.”

[R] `GameCopier:166` creates a fresh game. Its priority-grant counter starts at zero. `PhaseHandler:1182` counts outer priority grants, not every decision or repeated cast. [I] Specify inheritance of **remaining** budgets, including counter semantics and copy clocks. Otherwise the leaf and mainline predict different games.

### Consumers

Replace “That score is the only outcome number” with **“The seat score is the sole terminal utility. Each consumer declares its estimand, perspective, continuation policy, reduction and exclusions.”** [I]

| Consumer | Correct quantity |
|---|---|
| Policy and value | [C] Terminal reward \(z_i\). An unshaped undiscounted value predicts \(E[z_i\mid I,\pi,\text{opponents, budgets}]\). On the same information, \(V_0+V_1=1-P(\mathrm{cap})\). Never complement the other seat. Different private observations need not satisfy even that identity. |
| Bootstrap or λ | [C] Same-seat successors, terminal utility once, zero continuation thereafter. A truncated λ target mixes successor estimates and terminal utility. `rl.py:2429–2494` additionally supports rejection penalties and clamps value targets. [I] Separate shaping from score prediction or rename the value and audit it accordingly. |
| Rollout and search | [C] Mean of valid completion scores, with counts and uncertainty. Paired branches use common valid rolls. A finished copy gets root-seat utility, a horizon gets a bootstrap, and a failed copy gets neither. |
| Fixed, paired, head-to-head | [C] Mean model utility, mean matched difference, and \((1+\overline{z_A-z_B})/2\) respectively are sound. The last is a relative share, not expected utility. [R] `h2h_read.py:99–129` averages available seat legs within index, retaining singletons. [I] Specify complete-pair exclusion or retract “gives the same figure” when legs are missing. |
| Ante | [R] `ledger.py:467`, `certify.py:51–72`, `arms_report.py:191–201` assume decisive games, signed opponent corrections, an on-play baseline of half and seat complementation. [C] Opponent luck need not equal negative own luck. Choosing to draw also breaks the identification of on-play with the chance winner. [I] Estimate each evaluated seat's own payoff corrections, record the toss separately and re-certify. Until then retain an explicitly decisive-only diagnostic. |
| Binary diagnostics | [R] `finetune_value._auc` treats every label other than one as negative. [I] Define a separate binary estimand or use score calibration and ranking metrics. |

[R] Additional inventory entries include `baseline_reads.py`, `build2_read.py`, `m13_precon_report.py`, `decision_delta_probe.py`, `choice_read.py`, `sched_paired_read.py`, `critic_lookahead_read.py`, `precon_strength_report.py`, `qhead.py:580`'s decisive-pair read, and fork ingestion in `trajectories.py:488`. Freeze or migrate each explicitly.

**Clock.** [C] Zero penalises both policies for expensive continuations, including the opponent's expenditure. It lowers a fixed-opponent read, can favour cheaper inference, and contributes zero relative difference in head-to-head. Voiding instead conditions on completion and can reward censoring losing games. [I] Keep zero for deterministic resource exhaustion. Prefer void and a validity guard for an uncontrolled wall watchdog. If retaining the user's clock-loss rule, register hardware, batching, contention, copy allowances and a worst-case verdict sensitivity. The current 300/360 seconds both receive extra allowances, including rollout work [R].

## 2. Bridge

| Replace | With |
|---|---|
| “At the current pin this is already so” | [R] “`getSpellAbilities:90–100` collapses alternatives when the base is present. `getOriginalAndAltCostAbilities:104–156` re-expands them and then selects optional costs. No base-payable suppression is established by these two methods alone.” [I] Compare the final list against independent engine enumeration. |
| “An ask with one option, or none, never reaches the server.” | [I] “Skip only when the complete legal answer is unique. Count decline, zero picks, repeat counts, divisions and ordering. An empty mandatory domain is an engine disposition or an enumeration failure.” |
| “An answer the engine refuses is rolled back and asked again with that option closed, as the recipe's re-ask does today.” | [R] “Today's re-ask handles realizer vetoes, up to eight attempts. `playChosenSpellAbility:977` returns true even after failed play.” [I] “Commit or restore the whole action, including costs, triggers, RNG, observations and memory. Close only the failed continuation unless every completion is impossible.” |
| “Until `O-072`'s check exists, the present scan runs under the same snapshot” | [I] “An interim scan is diagnostic only. Use isolated state or a verified transaction. Unknown feasibility stays open. A memory snapshot alone does not qualify a mask for serving.” |
| “The rest of the heuristic's callbacks take one of five forms” | [I] “Specify typed conditional sequences, including partitions, assignments, quantities, order, repetitions, cancellation and engine-selected randomness. Audit effect code and controller implementations as well as callback signatures.” |

**Additional bypasses to close**

- [R] `AnvilOptions:311–347` deduplicates same-name hand cards and consults failed-cast memory. Its payability includes AI extra-mana hints and ward. `ComputerUtilMana:1355–1373` reserves combo pieces. [I] Remove strategic filters from both scan and execution. Ward is a later payment choice.
- [R] `PlayerControllerAi:1497–1629` still prepares triggers through `brains.doTrigger`, chooses copy targets, moves them away from duplicates and judges play effects. `ComputerUtil:296` vetoes no-stack effects by AI affordability. `Surfaces:955` excludes divided targets and misses stack abilities enumerated separately by `TargetRestrictions:556`. `CombatRealizer` drops attackers for tax and can replace declarations wholesale. `PlayEffect:145` filters AI-disfavoured cards. [I] Require end-to-end ownership of these branches.
- [R] Naming **does** inspect the opposing library and registered deck (`PlayerControllerAi:1802,1827,1872–1889`). [I] Bar privileged labels and fallback decisions from a purported information-set policy. Audit optional draw offers and sideboarding explicitly.
- [R] `quietProbe` saves one player's card memory and scratch RNG, swallowing failures. `ComputerUtilMana:646,1763` changes conversion state and can write `NumTimes`. `CostAdjustment:262` clears delve state. `ManaPool:253–260,337–359` removes and refunds real mana during tests, firing events. Census callbacks can themselves trip the loop guard. [I] Suppress probe traffic at source and compare complete state before and after, alongside `obs_diff`.

### Modal casts

Replace “It chooses modes, moves the spell to the stack, announces X … and then pays” with the following.

> [R] `PlaySpellAbility:581–713` freezes library visibility, announces X early where modes require it, chooses modes, adds splice, moves and changes text, adds keyword costs, sets up conversions, announces types and remaining values, checks restrictions, sets up targets, checks timing and post-stack legality, freezes the stack and pays. Failure restores state.

[I] Share that engine procedure where applicable. Preserve copy, trigger and no-stack semantics. The AI currently moves first, can veto splice and prechecks targets before modes (`ComputerUtil:83–160`). `setupTargets` also chooses the targeting player and checks MustTarget. Preserve mandatory, random, entwine, repeated and opponent-chosen modes. `makePossibleOptions` only performs preliminary filtering. Divide amounts with remaining minima and exact totals.

### Faults

Replace “A fault is answered by the heuristic and stamped” with “A recoverable decision fault invokes a legal stock answer once, with its full provenance. A failed recovery invalidates the game. Value and allocation failures invalidate their dependent computation.” [I]

[R] Stock answers can themselves be random. `EchoDraw` also draws for select-K and exempts payment and singleton picks. `Obs:881–892` writes a fresh null observation on snapshot failure, so stale reuse is not universal. Add malformed replies, invalid indices, missing observations, resource limits and failed application to the taxonomy. Provide an independent counter when the row cannot be written.

[I] Never assign model likelihood to fallback picks. Retain their transitions and flag affected returns as generated by a hybrid policy. Report faults per eligible decision, callback, seat, checkpoint and **affected game**, including differential exposure between arms. Unbuilt callbacks measure coverage. Infrastructure faults already suspend the source test. A low aggregate rate cannot excuse systematic substitution on a rare decisive surface.

## 3. Store and history

| Replace | With |
|---|---|
| “The store keeps the engine's whole event stream” | [I] “Store raw bus events plus typed semantic records at uncovered mutation, chance, information and decision sites. Preserve an ordered, versioned stream with parent ask, attempt, commit or rollback and copy lineage.” |
| “A reveal and a look fire no event.” | [R] “Reveal callbacks cover only some information changes. Capture delayed reveals, temporary shows, continuous look permissions, choice lists and private ordering. `notifyOfValue` already stores text, not a count.” |
| “the ones that only tell a screen to redraw and carry no content” | [R] “Preserve or expand meaningful notifications. `CardStatsChanged` carries affected cards and a transform flag. `PlayerStatsChanged` accompanies commander-cast changes. `CardDestroyed` is fieldless but meaningful.” |
| “The check replays the events between two consecutive snapshots” | [I] “Compare canonical state deltas at committed boundaries against typed mutations from an initial baseline. Distinguish derived fields, duplicate notifications, transient actions and projection-only changes. Independently test semantic coverage.” |
| “Only the mainline writes events at first.” | [I] “Copies inherit the permitted history prefix and append isolated local events for inference and replay, even when their full stream is not persisted.” |

[R] There is no dedicated bus record for draws versus other transfers, commander damage accumulation, monarch or initiative transitions, or every activation. Mana abilities resolve directly and emit a log (`MagicStack:220–245`). Mana events carry colour sets, losing multiplicity. `Zone.setCards` emits a complex update without contents. A move may emit removals, additions and a zone-change event. The watchdog can post off the game thread. [C] Snapshot equality misses a spend followed by a refund. Tape equality reproduces omissions too. Require exact event agreement, since `tape_replay.py:245–253` can downgrade differences to “same game.”

**Visibility.** [I] Freeze each fact at disclosure, with explicit per-viewer permissions before and after a move. Neither a public origin nor a visible destination authorises hidden order, future identity tracking, private decisions or arbitrary text. Revoke links after randomisation. [R] `ObsSnapshot:160,316–354` cannot express every viewer subset. [I] Test indistinguishable hidden worlds as well as seat permutations. Keep privileged data outside the serving projection.

**History.** [I] Keep visible damage, commander totals, life paid, mana and cost choices, counters, random results, triggered abilities, target changes and public declines. Deduplicate asks against their effects and current stack/combat state. Use variable-length payloads for multi-card reveals. Two turns are a reasonable initial local window, insufficient for extra turns, multiplayer and persistent knowledge. Carry lasting facts separately.

[C] The audit's 271.4 priority asks per seat imply roughly 543 priority events alone in self-play (`PhaseHandler:1203`), plus roughly 72 auto-source taps and their mana traffic. [I] Budget for order \(10^3\) events per game before measuring tails. No defensible compressed-size estimate follows.

## 4. The canonical training interface

**Replace §4.4's “A source hands the trainer an improved policy” and rules 2–8 with a detached logit-gradient interface.** [I]

> A source reads aligned decision records and current conditional logits. It returns eligible factors, detached descent directions, weights, the sampling and reduction rule, and separately evaluated diagnostics. The trainer minimises \(L=-\sum_f w_f\,\mathrm{stop}(d_f)^\top z_f/D\). Its logit gradient is \(-w_fd_f/D\). Regularisers and value losses are separately registered per recipe.

[C] Let \(p\) be current student probabilities, \(q\) the frozen teacher, \(B\) batch windows and \(e_a\) the chosen indicator. The following are the actual directions before normalisation.

| Case | Derivation and correction |
|---|---|
| Outcome | [R,C] `rl.py:67–108,335–349,2505,2627` sums labelled conditional log probabilities \(\ell_t=\sum_f\log p_f(a_f)\). One ratio \(\rho_t=\min(\bar\rho,\exp(\ell_t-\ell^\mu_t))\) multiplies the whole decision. \(A_t=\rho_t(r_t+\gamma v^s_{t+1}-V_t)\), with clipped V-trace recursion. Each eligible factor gets \(d_f=A_t(e_a-p_f)\). Divide by that seat trajectory's realised length and `traj_per_step`. No second ratio. A negative advantage can make \(p+d\) negative. This is a policy-gradient surrogate, not necessarily a distribution. |
| Engine | [R,C] `lookahead_target:280–300`, `lookahead_loss:149–202,230–244` give \(y_{\bar S}=q_{\bar S}\), \(y_i=q(S)q_i e^{Q_i/T}/\sum_{j\in S}q_j e^{Q_j/T}\). Direction \(y-p=(y-q)+(q-p)\), divided by \(B\). Only the first term vanishes outside \(S\). Other eligible factors anchor to \(q\). The exact implementation uses detached double-precision residuals. |
| Pair | [C] For \(S=\{a,b\}\), \(y_a=q(S)\sigma(\log(q_a/q_b)+(Q_a-Q_b)/T)\). Its initial direction is scaled by teacher pair mass. A conditional pairwise logistic loss instead has direction \((u-\sigma(z_a-z_b))(e_a-e_b)\). These differ in support, scale and semantics. [I] Choose explicitly. A binary preference alone supplies no calibrated value gap. |
| Imitation | [R,C] `scorer_loss:144–183` sums masked forward KLs over real teacher-forced factors and divides by \(B\), giving \(q-p\) as direction. Bernoulli uses one scalar, attack/count a combined distribution. A separate weighted value KL remains. A stock heuristic supplies one action, hence a one-hot label unless a distribution is separately obtained. |
| Critic | [I] Same tilt only given aligned, eligible action values for the evaluated seat. A state value alone cannot label alternatives. Retain the sketch's eligibility gates. |

[C] Removing division by realised length changes relative trajectory weights and gradient scale. A fixed divisor is reasonable for an episodic objective under uniform trajectory sampling. Declare the sampling unit, clipping, replay correction and normalisation. Today's λ switch is a probe. Specify the actual λ≥0.97 recursion, off-policy treatment and value targets.

[R] The pilot samples 64 tilted, 64 other and 128 anchor windows. It disables choice loss on forced and retry rows. Its regularisers differ explicitly from the outcome recipe in `v2-source-test.md`. [I] Replace “Every pick … takes that decision's evidence” with “Outcome evidence covers sampled factors jointly. Search evidence covers the evaluated choice. Other factors receive only declared supervision.” A common trainer can swap adapters. The recipes cannot otherwise remain unchanged.

| Missing decision-record fields | Required additions [I] |
|---|---|
| Common | Ordered factor prefixes, legal masks, STOP and repeat semantics, stable option-to-executor mapping, nested attempt IDs, visibility, exclusions and sampling probabilities. |
| Outcome | Actual behaviour log probabilities, temperature, overrides, trajectory boundaries, successor perspective, shaping and trace eligibility. |
| Engine/pair | Frozen reference or reproducible distribution, searched support, raw per-roll values and dispositions, common-roll IDs, natural/forced identities, allocation propensity, temperature and pair weight. |
| Imitation/critic | Teacher identity, conditioning path, distribution or hard label, task mapping, privileged-input provenance, critic version and continuation policy. |

[I] Test against the original losses after the student has moved, including negative advantages, masked factors, Bernoulli logits, unequal lengths and off-support student drift. A detached linear surrogate's scalar value is not a KL diagnostic.

## 5. Model and loop

[I] Keep the new driver and trainer. [C] The files contain 164 and 116 argument declarations. [R] `rl.py:1750` omits the scorer architecture selector. Preserve the reference and share tested primitives.

| Replace | With |
|---|---|
| “swapping the attackers assigned to two blockers leaves the same state” | [R,C] “`scorer.py:150,215,493` sums **nonlinear joint** projections of blocker and pick. A swap need not preserve that sum. Order without distinguishing context can still be lost.” [I] Retain assignment and ordering tests. |
| “The allocation head says where a search is worth its cost” | [R] “The existing allocation label predicts whether search crosses its acting margin.” [I] Specify fresh exploratory search, frozen-trunk fit, fitted threshold, uniform floor, population weighting and recall/cost validation. |
| “Today's holdout rows are reusable as data” | [I] “Old rows are diagnostic fixtures only. Generate a versioned v2 anchor bank and independent frozen holdout, with exact fork-state identity, continuation policy and valid completion counts.” |
| “A clone command copies the manifest's files to a new run with a new salt.” | [I] “Clone immutable, hashed state at a committed boundary. Verify identical continuation with unchanged randomness, then independently reseed generation, sampling, loaders and fitting. Preserve optimizer, replay cursors, schedules, guards, budgets and all referenced inputs.” |

[R] The scorer's stop-gradient attributes are unused and allocation returns zeros. [I] Test nonzero head gradients and enabled trunk gradients as positive controls. Freeze both heads during engine fitting. Explicitly add the scorer-compatible pilot fit, refresh and acceptance audit, option-identity validation through execution and every reader, and two-fit comparison drivers with within-game quarter-point averages, negative thresholds and all checkpoint identities. Define optimizer/replay handling when returning from an engine fit.

[C] Feature-based numbers work for finite enumerable domains. Float32 aliases adjacent integers beyond \(2^{24}\). Forge supplies sparse lists and `Integer.MAX_VALUE` keyword bounds. [I] Use exact integer identities and bounds, conditional legal sets, and hierarchical decoding for enormous domains. A memory fault cannot be the ordinary implementation of an unlimited answer.

## 6. Registry disposition

| Item | Close as drafted? | Keep open under its own name [I] |
|---|---|---|
| O-005 | No | End classification, consumer migration, copy-budget parity and Ante recertification. |
| O-006 | No | Semantic coverage, visibility, replay and copy history. Persistent knowledge remains O-075. |
| O-007 | No | Recovery validity, independent alternative enumeration and privileged fallback. Play/draw can be agreed separately. |
| O-008 | Partly | Forced-record rule after correction. Keep targeting, callback coverage, O-072 feasibility and stops separate. |
| O-009 | Partly | New loop and `tuck_filled` correction accepted. Keep error accounting, gradient instrumentation and probe removal until verified. |
| O-067 | Design only | Shared cast procedure, full target setup and modal refusal regression corpus. |
| O-068 | No | Memory-independent masks and transactional neutrality, including event and census isolation. |
| O-079 | No | Signed gradient interface, source-specific reductions, λ definition and equivalence tests. |

[R] The pinned registry ends at **O-090**. O-091, O-092 and O-093 cited by the proposals do not yet exist. [I] Create those entries when agreeing the revised contracts, and give the allocation fit, refresh audit, two-fit reads and Ante migration explicit owners.