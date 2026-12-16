# Astra's review of v2's contracts, second draft (2026-12-15)

Brief: `data/runs/gpt-2026-12-15-v2-contracts2/brief.md`, a narrow one. The commit reviewed is `f699fc3` ([ADR-0141](../decisions/ADR-0141-outcome-contract.md) and [v2-contracts.md](../design/v2-contracts.md) as second drafted). The review ran from 19:22 to 19:27. Its verdict is that both can be agreed after changes. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Forge's payment decides and pays one cost part at a time, so a refusal at a later part comes after an earlier one is paid | `CostPayment.java:147-166` read | Holds. Rule 2.2.10 now says Forge gives no whole undo, asks the build for a checkpoint with a proof, and voids the game where it fails |
| The rollback refunds no sacrifice, discard or life, and nothing rewinds the random stream | Not rechecked | Taken from the review, in 2.2.10 as its reading |
| The AI cast path adds splice before it moves the spell | `ComputerUtil.java:105-119` read | Holds. The second draft had the order reversed; corrected |
| The engine's cast procedure needs a controller without a screen, and the stock AI controller answers announcements with nothing | Not rechecked | Taken from the review; 2.7.1 names the controller as work of its own |
| The stack has its own guard that ends a game as a draw | `MagicStack.java:207-215` read (more than 999 objects, or a returning mandatory trigger, which the code's comment cites as rule 104.4b) | Holds. The depth guard is a cap with the reason `stack`; the returning trigger is a rules draw |
| A window cap that counts answered asks depends on who answers a seat | Follows from a heuristic seat answering no asks | Holds. The proposal is withdrawn; the cap stays on priority grants |
| A copy needs the turn, the grants used and the loop guard's state to inherit its game's budget | `Game.java:1156`; the loop state's place not rechecked | Adopted |
| An option the check cannot close turns a pass-only ask into a decision | Follows from rules 2.3.2 and 2.4.4 | Holds. Rule 2.4.4 names the price and asks for the check's exactness to be measured before the first rung |
| A reveal as a cost and an ask of another player are disclosures an undo cannot take back | Not rechecked | Rule 3.2.6 keeps what another seat was shown |
| Scry and surveil have arrangement callbacks and count events | Not rechecked | Rule 3.2.4 corrected to the review's reading |
| The loss's negative gradient is the weight times the direction over the constant, with the weight also held constant; the displacement of the scores is the optimiser's | Derivation | Holds. Rule 4.4.3 restated |
| No one constant reproduces today's weights when game lengths differ | Derivation | Holds. Rule 4.4.10 restated |
| The λ recursion needs the bootstrap named to match the probe | Not derived by the session | Taken from the review; rule 4.4.11 carries its form as a proposal |
| The pilot's tilted target is stored in single precision | `lookahead_data.py:855` read | Holds. Rule 4.4.13 names it |
| Expensive losing lines can leave training as clock voids | Inference | Adopted: an iteration prints and limits its clock voids |

---

**ADR-0141 — agree after changes.** [I] Keep the scores. Specify termination precedence, the counted unit, copy inheritance and the validity consequence of clock voids.

**v2-contracts — agree after changes.** [I] The common training expression works. The cast procedure is reusable, but the promised rollback does not exist. The mask, event and training contracts need the qualifications below.

[R] Reviewed `main` at `f699fc3` and Forge `master` at `a56adb3c27`, read-only. [R] marks readings, [C] derivations and [I] recommendations.

## ADR-0141

- **1, 9 — “A scheduled game has exactly one end kind” / “A stop on a copy …”** → [I] “Every scheduled game has one adjudicated disposition. Record intentional nonterminal stops separately, including drill completion and replay termination on the mainline. Record the initiating cause atomically with termination. Invalid records and failures are void, counts override synthetic winners, and late watchdogs have no effect.”

  [R] `AnvilRun:2930,2980,3277` stops mainlines. `MagicStack:209–214,536–550` also draws at stack depth above 999 or repeated mandatory triggers. [I] Explicitly classify those guards. Record raw winning seats before applying uniqueness, since `uniqueWinner` conflates zero and multiple winners. Materialise missing-worker rows and identify each rollout separately. The current harness merges completed rows only.

- **6 — “v2's window cap counts the asks the two seats answer, which is the unit that costs a forward call.”** → [I] “Count one per nonforced decision attempt across both seats, irrespective of answerer, including retries and fallback once. Define the same decision boundaries for heuristic and model play. Count forward calls separately.”

  [C] A heuristic can choose targets internally where the model answers several asks. Without equivalent instrumentation, the budget changes with the answerer. [R] Today's counter even precedes the inner priority loop (`PhaseHandler:1183–1255`).

- **6 — “A copy starts with what its mainline game had left of each budget.”** → [I] “Copy the turn, consumed decision count and current loop key and streak at the fork. Charge the fork decision exactly once. Retries consume budget even when game state rolls back.”

  [R] Feasible with changes. `GameCopier:165–210` carries rules and turn. `Game:1156` starts grants at zero. `Census:115–169` keeps loop state externally and exempts some copies.

- **5, 7 — “a read counts them before it reads a figure.”** → [I] “Report clock voids by arm and cause, including descendant timeouts. Suspend a verdict sensitive to missing results or exceeding registered void limits.”

  [C] Expensive losing lines can disappear from both training and evaluation before reaching a count. Bounds on reads alone cannot repair training selection. [I] Keep clocks void, instrument between-ask work and withdraw “Every scored cap reproduces from its seed” until demonstrated, including timed search descendants.

## v2-contracts

### §4.4 — training

- **3 — “a descent step moves the scores along the direction.”** → [C] “The negative score gradient is \(wd/C\).” For detached direction **and weight**, \(L=-\sum w d^\top z/C\) has precisely the stated sign. Shared parameters and Adam do not guarantee that score displacement.

- **4, 10 — “This is today's policy gradient exactly, apart from the constant.”** → [C] “For identical eligible factors, rewards and advantages, the unnormalised score gradients agree. Fixed normalisation changes relative trajectory weights.”

  [R,C] `rl.py:67–100,335–349,2506,2630` gives
  \[
  d_k=A_t(e_{a_k}-p_k),\quad
  A_t=\bar\rho_t(r_t+\gamma v_{t+1}-V_t).
  \]
  Clip the product of conditional ratios once. Today's divisor is trajectory length times trajectories per step. Unequal lengths preclude one equivalent constant. The scale change depends on the chosen divisor. [I] Specify which attempted picks enter each decision, their actual behaviour probabilities and how fallback transitions cross the trace.

- **11 — “the trace is cut by λ times the clipped ratio.”** → [I] “Set \(c_t=\lambda\min(c_{\max},\rho_t)\), separately clip the TD ratio, and specify the policy bootstrap.” [C] Keeping today's \(A_t\) above gives the next TD error coefficient \(\gamma\) on-policy, whereas the GAE probe gives \(\gamma\lambda\). To match that probe bootstrap from \((1-\lambda)V_{t+1}+\lambda v_{t+1}\). [R] The sketch specifies λ≥0.97, not a particular value.

- **5, 6 — “ends with all its mass on the best searched option” / “Its step is scaled by the mass …”** → [C] “Repeated exact retilting concentrates the searched mass on its maximisers. Only the tilt component scales with pair mass.”

  [R,C] `lookahead_target:280–300` gives \(y_i=q(S)q_i e^{Q_i/T}/\sum_{j\in S}q_j e^{Q_j/T}\) inside \(S\), otherwise \(q_i\). Thus \(d=(y-q)+(q-p)\). Other **eligible, stored-path** picks correctly receive \(q-p\) (`lookahead_loss:272–311`). For a pair the conditional target is \(\sigma(\log(q_a/q_b)+(Q_a-Q_b)/T)\).

- [R,C] **7–8 hold.** Forward KL gives teacher minus student, including the joined attack/count distribution and scalar Bernoulli residual (`scorer_loss:109–185`). The value KL is separate. A state critic supplies baseline and bootstrap, an option critic needs comparable action values.

- **13 — “Its direction equals minus that loss's gradient”** → [I] “Compare weighted, normalised gradients under matching reductions, separately test deliberate differences, and require exact zero for identical numerical probability paths.” [R] `lookahead_data:855` rounds tilted targets to float32. Shared double softmax alone cannot guarantee equality through that path.

### §§2.2–2.7 — execution

- **2.7.1 — “all come from that one change.”** → [I] “Reuse `PlaySpellAbility` with a headless controller and cost visitor, explicit execution results and separate rollback.”

  [R] The stated ordinary human ordering holds. The core accepts `PlayerController`. `HumanCostDecision`, target selection and mana input require human/GUI machinery. Stock AI returns `AiCostDecision`, null for many announcements and assertion placeholders for payment methods (`PlayerControllerAi:321–349,1451–1467`). `ComputerUtil:105–166` splices **before** moving, permits deferred targets after modes, and marks all abilities skipped on payment failure. Mana calls the controller (`CostPartMana:169`).

  [I] Preserve play-effect additional costs (`isFree` skips all payment), no-stack resolution, trigger preparation and optional copy retargeting separately. [R] Copies and triggers already have partial bridge hooks (`CensusPlayerController:228–279`).

- **2.2.10 — “the game returns to the state before its first ask”** → [I] “Require a verified pre-action checkpoint including controller memory and RNG, or void on failed restoration.” [R] AI rollback is disabled. Manual refunds omit sacrifice, discard and life. Stack rejection can follow reported success. `GameMemento` excludes controllers, `UndoManager:288` resets a counter without rewinding randomness. `AnvilRun:4714` demonstrates separate RNG capture. Today's eight attempts concern `CastPlanRealizer`, not combat.

- **2.4.4 — “The check is sound before it is exact.”** → [I] “Retain unknowns only behind verified rollback. Skip priority only when pass is proved unique.” [C] Unknowns can manufacture decisions and defeat the projected savings. Refusals measure sampled failures only. [R] `getAllPossibleAbilities` also needs separate optional-cost expansion.

### §3.2 — disclosure

- **6 — “An undone action discloses nothing.”** → [I] “Capture immutable, seat-filtered facts synchronously. Buffer publication, expose entitled facts to nested asks, and prohibit speculative rollback across irreversible disclosure.” [R] `CostReveal` reveals during payment, Assist asks another player, and targeting can change chooser. [C] Committed-only history can hide legitimate information. Rule 8 must reconcile attempted snapshots with undo marks and test intermediate disclosures.

- **4 — “A scry, a surveil, a search of a library … reach no callback today”** → [R] “Scry and surveil have arrangement callbacks and count events. Library searches have zone-choice callbacks. Record the actual identities seen and viewers.”