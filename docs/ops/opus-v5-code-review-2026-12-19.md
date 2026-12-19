# An Opus instance's review of interface version 5's fork code (2026-12-19)

Reviewed: the fork's version 5 work as it stood uncommitted at 13:45 on 12-19, which became `6d57c0f4a6` on `v2-build1` unchanged: `V2Pay`, `V2Check`, `V2Targets`, `V2Damage`, `V2CostDecision`, `V2CostAsks`, `V2Costs`, `V2Controller` and `V2Asks`, with the hand-built tests. The session that built version 5 launched it as a subagent, briefed to break the code and not to confirm it. It ran 8 minutes in a scratch worktree, wrote two tests and committed nothing.

**Verdict as given:** two claims were broken and reproduced by a failing test each. A cast paid with mana spent as though it were any colour was closed as unpayable, which hides a legal action. Life chosen for a Phyrexian part was never paid when the heuristic finished the payment. Six more findings were made by reading.

**The session's reading:** findings 1, 2, 3, 4, 6 and 8 hold and are fixed in the fork's next commit, `4837a03196`. Finding 5 holds, the engine shares it, and it is left with `O-183`. Finding 7 is the design's number cut. The proof chain that was running on `6d57c0f4a6` was stopped and launched again whole on the fixed jar, as the bar says.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| 1. Mana spent as any colour or type (a card played by Intellect Devourer, Hostage Taker or Gonti; a granted conversion; snow for a colour) is not read by the payment's bound, which closed every source | The reviewer's test `manaOfAnyColourFromAMayPlayOptionPaysTheCast` | **Fixed.** Where the pool converts a colour the bound and the read-ahead are off and every source is offered (`pay_unbound:convert`). The test passes |
| 2. Life chosen for a Phyrexian part is not paid when the payment ends by a fault, a void or a dead end outside an action | The reviewer's test `lifeChosenForAPhyrexianPartIsPaidWhenALaterStepFaults` | **Fixed.** The life is paid wherever the payment the heuristic finished stands. The test passes |
| 3. A `redo` on a payment's call says its asks did not stand while the lands they tapped stay tapped | Read against point 2 of the design | **Fixed for a fault.** A fault at a step of a payment writes no `redo`: the fault's row says where the seat's part ended. A dead end outside an action keeps its `redo`, with the why `dead_end`, which the design now defines as answers that were applied before the heuristic finished the call |
| 4. A fault at a later pick of a cost part of several picks leaves the earlier picks as the model's while the heuristic decides the part anew | Read | **Fixed.** The picks of one part are steps of one call, and the fault's `redo` closes them all. A set the part tests whole stays a call of its own |
| 5. Of two floating units of one colour, the pool offers and spends the first; a later snow unit that a snow part needs is not offered | Read, not reproduced | **Left.** The engine's own `tryPayCostWithColor` takes the first as well; it is `O-183` |
| 6. The read-ahead puts a unit on a part by its colour alone, which restricted mana does not follow | Read | **Fixed.** A source whose mana is restricted is not read ahead |
| 7. A number ask is cut at 99 above its least | Read | **By design** (point 12), counted `number_cut:` |
| 8. The test of whether a yes-or-no payment can be paid reads the cost as written, without reductions | Read | **Fixed.** On a board with cost reducers the payment is not held unpayable |

**What the reviewer attacked that held:** the ranges of a combat damage division under the legacy order and the free division, with trample, deathtouch, a planeswalker or battle defender and a divided attacker; the X bound with two-brid, coloured X, XX and reducers; the read-ahead on hybrid and Phyrexian parts; the targets against the person's `TargetSelection`; the ports of the sacrifice and tap parts; and the payment's and the re-asks' loops.

## The reviewer's report

**1. A cast with "spend mana as though it were mana of any colour/type" from a may-play option is unpayable for the seat. A legal cast is hidden. Reproduced.**
- Board: the seat has Intellect Devourer and three Mountains. Phantom Warrior ({1}{U}{U}) is exiled with the Devourer. The listing offers the cast (`check_unread:controller`). At the first payment ask every Mountain is closed (`pay_source_closed=3`), then `pay_unpayable=1`, `pay_dead_end=1`, `undo=1`.
- Cause: `V2Pay.options` calls `V2Check.rest(...)` directly. `rest`→`covers` tests parts with `ManaCostShard.canBePaidWithManaOfColor`, which knows nothing of the pool's conversion matrix. `Board.wild="convert"` is set only for a `ManaConvert` static in play. The may-play option's `MayPlayIgnoreColor`/`MayPlayIgnoreType`, a granted `ManaConversion` and `isIgnoreSnowSourceManaCostColor` all arrive through the `matrix` argument or `pool.isSnowForColor`. `unread()` catches these for the listing only; the payment loop never sees them. `after()` does honour the matrix, so the read-ahead and the bound disagree.
- Fix: skip the bound when the matrix is not the identity or `pool.isSnowForColor()`.

**2. Life chosen for a Phyrexian part is never paid when the payment ends by a fault, a void or an unmarked dead end. The cast stands for free. Reproduced.**
- Board: Vault Skirge ({1}{B/P}), a Mountain and a Forest. Step 0 picks `life`. Step 1 faults, and the heuristic pays {1}. The cast is on the stack and life is 20, not 18.
- Cause: in `V2Pay.pay`, `p.payLife(life, ...)` runs only after the loop. The dead-end return outside an action, the fault return and the void return all skip it. The same holds for life paid for a black part.

**3. The frame says a payment's earlier answers "did not stand" while the game kept them.** Both the fault path and the `dead_end` path mark `redo` on the whole payment call. The sources the seat already picked stay tapped and their mana stays on the cost. A reader that drops redone asks loses decisions that shaped the state, and one that keeps them contradicts the mark.

**4. Multi-pick cost parts: a fault at a later pick hands the whole part to the heuristic, but the earlier picks' calls stand as the model's. Read, not reproduced.** `V2CostDecision` loops `pickOne` one call at a time (a discard or a sacrifice with different names, a tap of creatures that share a type, a first card and then the rest). Only the faulted pick's call gets a `redo`.

**5. A floating-mana option can be hidden. Read, not reproduced.** `options` stops at the first unit of a colour that meets the restrictions, even when the cost does not need it. A later snow unit of that colour, needed for {S}, is never offered. The engine's `tryPayCostWithColor` has the same first-match habit.

**6. `after()` uses `ai_payMana(String)`, not `payMana(Mana)`. Read, not reproduced.** It ignores the mana's restrictions and snow for a colour, so the read-ahead can put the unit on a part the engine would not.

**7. A number cap hides legal answers. Read, not reproduced.** Every number ask is cut to its least plus 99. This is known by design, but it is the one place the damage ranges are not exact.

**8. `payable()` reads the unadjusted cost. Read, not reproduced.** A reduced trigger or unless cost can read as unpayable, and the answer is forced to no. No card in the pools was found that reduces such a cost.
