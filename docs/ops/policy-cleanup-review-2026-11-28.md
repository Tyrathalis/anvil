# Review of the 2026-11-28 policy cleanup draft

**Doc status:** survey · a second session's review of the draft that prunes the standing rules (114 to 53), trims CLAUDE.md and shortens the style guide: what holds, the adjustments proposed and the reasoning for each, and the question of the sampled-serve smoke. Taken 2026-11-28 beside the live `m13-nosearch` arm. For discussion with the user; nothing in it is applied. A record; not rewritten.

## Verdict

The draft's direction is right and most of it should land.
Eight adjustments are proposed below.
None is applied: the branch holds the draft as its author wrote it, and this document.

The draft moved branches.
It was committed on `audit-land-now` (`744113c`), which the close plan merges for its telemetry code.
It is now on `policy-cleanup`, cut from main, with the same five files byte for byte.
It merges at the same break as the others, on the user's word (11-28), last in the order.

## What was checked

- The draft's `standing-rules.md` and `standing-rules-retired.md`, read in full against main's.
- The CLAUDE.md, status-archive and style-guide diffs, read in full.
- The counts: 114 rules on main, 53 in the draft, 52 moved to the retired file. They hold.
- One "enforced in code" claim, the join's match rate. It holds: `rl.py` aborts the phase below `--search-join-min`.
- Whether the mechanisms named as inactive are inactive, for the rules questioned below.

Not checked: the other "enforced in code" claims (the store reader's schema gate, the format identity test, `search_join.py`'s acted-window record, the un-acted drift guards).

## What holds

- **Nothing is deleted.** Every removed rule is in the retired file verbatim, with a date and a reason. That is the file's own maintenance rule.
- **The retirements by mechanism are mostly right.** The M10 conditioning and mint rules, the M9 certifier rules, the drill and curation cycle and the M11 scorer govern machinery that is off or deleted.
- **The duplicates of CLAUDE.md can leave.** Fork discipline, the launcher line and deferral routing each had two homes.
- **The merges read correctly** where three rules said one thing: the legality mask, the ability key, the measure-before-building family.
- **The archive moves are verbatim.** The closed-build bullets and the long state-table cells are whole in `status-archive.md`.

## The adjustments, and why

### 1. Keep the sampled-serve smoke active until code replaces it

The draft retires this line under "inactive mechanisms":
"The trainer reconstructs every serve-side carry the server activates for the serving checkpoint; the driver probes the checkpoint (`--sched-carry auto`). The sampled serve path is smoked whenever a serve tag or carry lands."

The line holds two rules.
The first half is enforced: `selfplay.py --sched-carry` defaults to `auto` and probes the checkpoint.
The second half is a habit that nothing enforces, and this line is its only written home.
The section below takes the smoke on its merits.

### 2. Keep "veto-elevated run stores never enter a training mixture"

The draft retires it with the drill rules.
It is a ban on data, not on a mechanism.
`data/training/d6-run16`, `d6-run18`, `d6-run19` and `d6-run20` are on disk today.
A rule that says "permanently" should leave when the stores do, which is the stale-data pass's decision, or when a loader refuses them.

### 3. Keep three training lessons that outlive M10

- "An aux target's shape is a behavioral prior" ([ADR-0076](../decisions/ADR-0076-d6-probe-read.md)).
- "A dense aux term never trains on the policy's own emissions without a grounded anchor of comparable mass" ([ADR-0085](../decisions/ADR-0085-m10-probe1-read.md)).
- "A distilled clone of the executor cannot learn where the executor is wrong from the executor's own features" ([ADR-0096](../decisions/ADR-0096-m10-closeout.md)).

Each was measured in M10, but none names M10's machinery.
The next two candidate arms are soft targets and online surface distillation.
Both add an auxiliary term fed by the loop's own output, which is the case these rules price.
The retired file's September preface also says the M10 route's general lessons "survive in the active file's neighbours" and names ADR-0085; the draft would make that sentence false.

The four fixed-label-batch rules (ADR-0087, ADR-0088) can retire as drafted. No fixed label batch is in the recipe or queued.

### 4. Do not call the tau rule enforced

The draft retires "the allocation head's tau is re-derived every cycle on the searched windows weighted to the population" as enforced in `selfplay.py`.
The 11-27 audit measured tau sliding from 0.038 to 0.0078 over the control arm.
One of the queued recipe changes exists because the allocation term did not carry its sampling weights.
The code does re-derive tau; whether it does so soundly is an open question.
A rule under question stays in front of the reader until the question closes.

More generally, "enforced in code" should mean a named test or guard that fails loudly.
The draft's retirement lines name a file, not a check.
Each should name the check, or the rule stays.

### 5. The new gradient-and-owner rule needs an ADR

The draft adds: "Every training change verifies nonzero gradient on every expected path, and every served head has a named training owner."
It cites the audit review, which called the idea sound and routed it to scoping.
Three things are missing.

- **A decision.** The file's first paragraph says each rule links to the ADR that gave rise to it.
- **A definition of "expected".** `pay_*`, `plan_*`, `sched_*` and `opt_*` show zero drift over the control, some by design.
- **An instrument on main.** The gradient norms by parameter family are on `audit-land-now`, not merged.

The recipe of record also breaks the rule as written: the served surface heads are frozen and have no training owner.
A standing rule the control violates should arrive with the decision about what to do, which is the surface-distillation arm's question.

### 6. Restore three clauses lost in merges

- **The ability key's proof.** "The proof of any change to the key function is the byte-identical pool re-dump." The queued change that loads the ability table into the trainer makes this live.
- **The pick-vs-leaf precision bar.** "A gate clears the arithmetic's precision bar on the held-out curve before it earns a read."
- **The paused arm.** "A paused arm resumes its budget." `m13-nosearch` was paused for a reboot this week.

Each is one clause on an existing line.

### 7. Keep one comparability warning in CLAUDE.md

The draft moves this to the archive, from both the Now block and the pin row:
"no with-lookahead figure of an earlier jar compares with one on this pin."
It is a warning about a present hazard ([ADR-0133](../decisions/ADR-0133-m13-search-copies-leak.md)), not history.
One clause in the pin row keeps it.

The rest of the CLAUDE.md trim is sound.
Moving the map to documentation passes matches practice: its Now panel is already stale.

### 8. The style-guide cut is the user's decision, in two parts

- **The sentence rules.** The draft drops rules 5 to 9 of "Sentences": one parenthetical, the semicolon limit, no arrow chains, bold once, lowercase status words. The draft's own Now block is written without them ("alloc search + ADR-0119 rung-2 value recipe", "D1–D4 and D6 done"). It is shorter and harder to read cold. The guide was adopted on 11-09 to stop exactly that register; the choice is whether three weeks changed the user's mind.
- **Two open items are closed without an answer.** The guide lists the 370 dated comments and the glossary's "pin", "fork" and "rung" rows as waiting on the user. The draft keeps the working text and drops the note that a question is open.

With adjustments 1 to 6 the active file lands near 60 rules.

## The sampled-serve smoke

### What it is

A 16-game harness run against a sampled server, then `rl.py --max-traj` on the result, read for `tripwire_viol`.
The tripwire recomputes each recorded behavior probability under the trainer's forward pass.
A mismatch means the server and the trainer disagree about what the model did.

### Why it exists

Every M12 read served greedy.
The sampled path broke twice between loops and no read saw it ([ADR-0113](../decisions/ADR-0113-m12-loop-wiring.md), 09-18 addendum).
The loop wiring's first two smokes spent about 1.5 hours on breaks that predated it.

### For keeping it as a habit

- It costs minutes and finds a break before a launch does.
- It sees a class of fault no greedy read can see.
- A person reading a smoke looks at more than one number: unserved asks, model errors, the join's census.

### Against it as a habit

- **It depends on a session knowing the trigger.** The list is "a serve tag, a carry, the batcher, `sampling.py`, a checkpoint lineage change". A session that does not know its change is on the list does not run it.
- **Habits around flags have failed here.** The loop already prints `tripwire=N` and `fallbacks=N` as anomaly flags each iteration. The Monte Carlo rollouts' 33,503 fallbacks per iteration sat in the server's counts from 11-20 to 11-27.
- **It is partly redundant today.** Loops now run back to back and every one serves sampled. Each loop's first iteration computes the same tripwire. The 09-18 condition, months with no sampled run, does not hold.
- **It needs a free port and a quiet enough box**, which a live arm does not always leave.

### Would code be better

Yes, for the check. No, for the judgment of when a change is risky.

The cheapest form is a gate on the loop's first iteration, about thirty lines in `selfplay.py`:

- halt if `tripwire_viol` is above its expected level;
- halt if the server logged a model error;
- halt if any tag's fallback count is nonzero outside a declared allowlist.

The numbers are already computed, so the gate costs no box time.
It fires on every launch, whether or not anyone remembered.
It would have stopped `m13-control` at iteration 0 on 11-20 with the Monte Carlo finding the audit made a week later.
It is the "guard on the server's fallback count" the audit review routed, with the tripwire added.

Its limits:

- **It fires after a launch, not before.** A broken change costs one iteration, 20 to 80 minutes by arm. A `--preflight` of 16 sampled games before iteration 0 would cut that to minutes and add them to every launch. The gate alone is likely enough.
- **It needs its thresholds read first.** The expected `tripwire_viol` is 0 by the memory of 09-18; the control's and the big run's series should confirm that before a halt is wired to it.
- **It covers loops only.** A sampled server used outside a loop has no gate. No such consumer exists today.

### Proposal

1. Split the rule. The carry half retires as enforced, naming `--sched-carry auto`.
2. The smoke half stays active, reworded: "A serve-path change is smoked sampled before a loop, until the loop's first-iteration gate lands."
3. Build the gate at the close, with the other work "before any arm" in the close plan.
4. When the gate is on main, the smoke half retires as enforced, naming the gate.

## Housekeeping

- **`audit-land-now` still points at the draft commit.** The reset to its one telemetry commit was refused by the session's permission mode and is the user's to run: `git -C .claude/worktrees/audit-land-now reset --hard c360e19`. Nothing is lost; the content is on `policy-cleanup`.
- **The earlier prune is accepted** (user, 11-28). It was enacted at the 11-16 pass; only the user's read was open. The Now block's "a read of the pruned standing rules" closes with this draft's own Now rewrite.
- **Merge order at the close.** The code branches first, then the close's own edits to CLAUDE.md, then this branch. Its `standing-rules.md`, retired file and style guide merge untouched. Its Now block is a snapshot of 11-28 and is rewritten on top of the close's state, keeping the draft's shorter shape.
- **The close plan on main does not name this branch yet.** It gets its line when the adjustments are settled.

## Addendum 2026-11-28, later: the gate is built, and two statements above are corrected

The user chose the gate. It is on branch `loop-first-iter-gate`, unmerged, and the close plan on main now names it and this branch.

Two statements in "The sampled-serve smoke" were wrong:

- **"The loop already prints `fallbacks=N`."** That flag reads the engine's census, which showed 1 to 3 per iteration. The loop never read the server's counts file, where the 33,000 sat. The flag was not ignored; it did not exist.
- **"The expected `tripwire_viol` is 0."** Over 728 recorded iterations it is 0 to 5, and nonzero in a quarter to a half of them. The gate's bar is 10.

One consequence for the proposal: the gate halts any loop on the pinned jar with the Monte Carlo share on. It is sound to turn on only with the fork's bridge isolation, or with `--first-iter-gate off` until then.

## Addendum 2026-11-28, evening: five adjustments applied on the user's word; two stay open

Applied to the draft on this branch (the active file is now 55 rules):

- **1, the smoke.** The carry half is retired as enforced. The smoke half is active, reworded, and names the gate that replaces it.
- **2, the veto-elevated stores.** Back in the active file, unchanged.
- **4, the tau rule.** Back in the active file, without the "enforced" label.
- **5, the gradient-and-owner rule.** Removed from the draft. It is routed to an ADR with the surface-distillation arm, where the frozen surface heads get their decision.
- **6, the three clauses.** Restored on their lines.
- **7, the comparability warning.** One sentence in CLAUDE.md's pin row.

Open, under discussion with the user: adjustment 3 (the three M10 training lessons) and adjustment 8 (the style guide).

## Addendum 2026-11-28, night: the style guide is settled (the user)

- **The sentence rules stay, in every kind of document.** Terse text has no legibility advantage; the problem in state documents is staleness, not grammar.
- **State documents shorten by archiving.** The guide gains two state rules: closed work leaves in the session that closes it, and a document near its cap is shortened by moving stale text out, never by compressing what stays. The caps are unchanged.
- **The draft's Now block is rewritten in full sentences** with the same content. It is 524 words; the archiving, not the fragments, was what made it short.
- **The dated comments leave in one sweep.** Routed in the M13 plan.
- **The glossary's "pin", "fork" and "rung" rows are confirmed** as worded.

Adjustment 8 is closed. Adjustment 3, the three M10 lessons, is the one item open.

## Addendum 2026-11-28, last: the three M10 lessons stay, one reworded (the user)

All three are back in the active file, which is now 58 rules.
The first is reworded on the draft author's objection.
Its second sentence, "what the latent predicts is what the policy is nudged to enact", described ADR-0076's plan latent; the soft-target term is a loss on the policy's own distribution and has no latent.
The new sentence states the lesson for both cases and cites ADR-0135's section 6 as the second instance.
Every adjustment is now settled.
