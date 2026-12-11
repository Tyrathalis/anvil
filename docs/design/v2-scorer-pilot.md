# The v2 scorer pilot: a unified option scorer distilled from `iter-405`

**Doc status:** living · plan of 2026-12-11 for the second of [ADR-0139](../decisions/ADR-0139-m13-closeout.md)'s three pre-charter pieces (registry `O-071`); nothing is built and its lines are not yet pre-registered

The pilot asks one question: does a fresh network whose every decision is one function, score(state, context, candidate), reach `iter-405`'s strength when it is trained only to match `iter-405`? It is v2's first rung run on today's inputs. The direction is in the [sketch](v2-value-architecture-sketch.md); the session that planned it is in the [record](m13-running-record.md), 12-10 23:22 to 12-11.

## What is decided (the user, 12-10)

- **The network is v2's architecture from a fresh start.** It is not `iter-405`'s trunk with a new head.
- **The pilot is Python only.** It keeps today's observation, today's served surfaces and today's bridge on the pin `2d10c8b369`, with the mode gate on and no ability text at the pointer, since `iter-405` was trained that way. The payment tag is not served and is not in the pilot.
- **A fail does not stop v2.** It decides whether the charter may assume a fresh network, one scorer and a supervised first rung, or carries a fallback.

## The design the session proposes (not built, not reviewed)

- **One scorer.** A logit is the dot product of a query and a key. The query is made from the state read-out and a context: the task, the asking method, a context entity or ability, the running sum of the picks so far. The key is made from the candidate: an entity's trunk output, a player, an ability descriptor, a number carried as a value, or a literal (pass, stop, yes, no, none).
- **Every served head becomes a candidate list.** Priority, cast targets, X, the yes-or-no and number tasks, the mulligan tuck, attack, block and the six served surfaces of [`anvil/policy/model.py`](../../anvil/policy/model.py). A selection is decoded one pick at a time.
- **No fixed caps in the scorer.** A number is a candidate with its value as a feature; a set or an ordering is decoded for as many picks as it needs; the combat count is not a head. The stores still hold only what the capped model produced.
- **The value head stays** as an output that is not a decision, since Ante and the reads ask for it.
- **Training is distillation.** `iter-405` runs on the same batch and the student matches its distribution at every decision factor, on `iter-405`'s own games on the pin.
- **Serving.** The student returns what `AnvilNet.act` returns, so the present server and harness play it.

## The read, and what each outcome means (agreed in outline; the numbers are not pre-registered)

The read is a paired plain read against `iter-405` on the pin, with agreement by surface on held-out games beside it. The session's first draft of the numbers was a pass at a paired difference of −1.0pp or better and a fail at −2.5pp or worse on 5,000 games. The user asked what a fail changes, and the answer replaced the two lines with three diagnoses:

- **Agreement is low on a surface.** The scorer's form is wrong there. The charter keeps a joint form for that surface.
- **Agreement is high and play is weak.** The student drifts into states `iter-405` did not visit. The student plays, `iter-405` labels its states, and that becomes part of rung 1.
- **The loss is still falling at the budget's end.** The played gap is read at a quarter, a half and the whole budget; if it is closing the budget is doubled once, and the fitted curve is rung 1's cost estimate.

A flat gap that traces to neither a surface nor drift is the outcome that changes course: rung 1 then starts from `iter-405`'s weights.

## Before the fit launches

1. The budget is sized on a subsample, and the lines above get their numbers and go to the user.
2. The store of `iter-405`'s games on the pin is named, or generated through the launcher.
3. The arm's file is written under `docs/data/arms/`.
