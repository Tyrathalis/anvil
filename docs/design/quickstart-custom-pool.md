# Quickstart: train Anvil on your own card pool

**Doc status:** reference · run the BC → self-play loop (and, optionally, the search) on your own decklists in a supported format, with the defaults that worked externally

**Who this is for:** you have a set of decklists (a small meta, a single-deck mirror, a cube's
decks, your Commander playgroup's decks) and want a pilot that plays them at Forge-heuristic
strength or better, on one consumer box, in a few days. The first outside run was Kryptic's in
September 2026, a single-deck Constructed mirror: BC 38.9% → self-play 55.2% against the heuristic
in under a day of training ([devlog](../devlog/2026-09-07-session2.md)).

**What you get:** a checkpoint that plays your decks through Forge's own AI controller, a paired
winrate read against the Forge heuristic, and a trajectory store of every game (observations,
decisions, outcomes) you can mine for card statistics.

**What you do not get (yet):** human-like play (there is no human game corpus), multiplayer, and
luck-corrected reads (those need a value critic trained on your pool; the raw paired read is what
you use).

## Pick your format

Every command below takes two format settings and one directory. Set them once in your shell:

```bash
SLOT=dc; GAME=Commander; POOLDIR=data/pool
```

That line is for **1v1 Commander** (40 life, 100-card singleton decks), which works end to end.

```bash
SLOT=pauper; GAME=Constructed; POOLDIR=data/pool/pauper
```

That line is for **Constructed** (60-card decks; any lists, the slot's name is historical). The
model row for it landed 2026-09-27 ([ADR-0120](../decisions/ADR-0120-constructed-model-row.md));
it is proven at the encoder and the checkpoint loader, and the first played Constructed games are
yours — read the excluded list and the featurizer's errors on your first 20 heuristic games before
spending hours. Any other Forge game type still needs its row
([format onboarding](format-onboarding.md#adding-a-format)).

`GAME` is the Forge game type the engine plays (`--format` on runs and reads). `SLOT` is the pool
slot your decklists live in (`--format` on `anvil.pool` and `anvil.encoder`, `--pool-format`
everywhere else). [Format onboarding](format-onboarding.md) explains both, lists what runs today,
and has the checklist for a format that is not here yet.

## 0. Prerequisites

| Thing | Why |
|---|---|
| Linux or macOS, 16+ cores, 32+ GB RAM (everything below was measured on Linux with 64 GB) | Forge workers are the bottleneck: ~5 CPU-seconds per game, one JVM per worker at 2 GB heap. Under 64 GB, keep the two memory flags in the §7 command. Nothing needs systemd or `/proc`; the run launcher (§7½) is plain Python |
| An NVIDIA GPU with ≥ 12 GB (a 4090 is what everything below was measured on) | the decision server and the learner; the self-play loop, the RL trainer and the model server take `--device cpu` (generation then waits on inference), the BC trainer and the paired read pick the device themselves |
| JDK 17+ and Maven | building the Forge fork (Java 26 works; the fork compiles at release 17) |
| Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/) | the Anvil package |
| ~30 GB of disk | the fork, the Qwen3 embedding model (~8 GB), stores and checkpoints |
| A display is optional | Forge initialises AWT before the CLI dispatches. With `DISPLAY` unset the harness uses the desktop session's display when it finds one and otherwise launches the workers with `-Djava.awt.headless=true`, so a headless box and macOS need nothing. A `DISPLAY` that points at a dead display still makes the JVM exit 1 silently; unset it |

Optional, for unattended runs: the [Claude Code CLI](https://claude.com/claude-code) installed and
logged in (`claude login`). With it on the path, the run launcher (§7½) answers its own alerts by
running a short read-only headless session that pushes to your phone and messages the Claude Code
session doing the work. Without it, the alert queue and a desktop toast are the coverage.

## 1. Build the Forge fork

Anvil runs on a fork of Forge with the bridge, the observation recorder and the search
machinery (`Tyrathalis/forge`, branch `master`). Upstream Forge will not work.

```bash
git clone --filter=blob:none https://github.com/Tyrathalis/forge.git
```

```bash
export FORGE_DIR=$PWD/forge
```

```bash
(cd forge && mvn -P windows-linux -pl forge-gui-desktop -am package -DskipTests)
```

The jar lands in `forge-gui-desktop/target/*-jar-with-dependencies.jar`. Anvil finds the fork
through `FORGE_DIR`. Keep it exported in every shell you run from: the pool tooling falls back to a
`forge` checkout beside the Anvil repo (this layout) when it is unset, but the game harness does
not, and fails with `no forge jar`. The cardsfolder scan is loud when the path is not a Forge tree.
Every run manifest pins the jar's SHA-256 and the fork commit, so rebuilding the fork mid-run is
refused, not silently absorbed.

## 2. Install Anvil

```bash
git clone https://github.com/Tyrathalis/anvil.git && cd anvil && uv sync
```

Everything below runs from the Anvil checkout with `uv run`. Data lives under `data/` in the
checkout (gitignored).

## 3. Make the pool

A pool is a manifest (the card list + the decks, content-hashed into a pool version) plus the
`.dck` files installed into Forge's user deck store, which the workers resolve by name.

**Decklists.** Put one file per deck in `$POOLDIR/raw/decks/`, named by a numeric id: `<id>.txt`
in MTGO export form (`4 Lightning Bolt` per line), and beside it `<id>.json` holding `{}` (the
build reads it for provenance; the fetcher fills event metadata there). Every card name must exist
in the fork's `cardsfolder`; unresolved names exclude the deck and are reported. The deck shape
each slot accepts:

- **`dc`:** 99 main-deck cards, then a line reading `Sideboard`, then the commander (or a partner
  pair). Singleton. A blank line alone does not separate them: the commander then counts as a
  main-deck card and the deck is excluded.
- **`pauper`:** 60 main-deck cards (or 40 with `--main-size 40` on `build`, for Limited decks;
  untested, so smoke 20 games first), then a sideboard of ≤ 15. 4-of limit on non-basics.

Two decks is enough for a mirror; a Limited set wants dozens (draft them with Forge's own draft AI
or any drafter you trust, export, and drop them here).

**Banlist.** The build **drops every deck containing a card on the slot's banlist**: the Duel
Commander list for `dc`, the official Pauper list for `pauper`. If that is your format's list,
snapshot it:

```bash
uv run python -m anvil.pool --format $SLOT banlist
```

If it is not, the `pauper` slot builds without one: add `--banlist none` to the `build` command
below and no snapshot is needed (the manifest records `"fetched": "none"`). The `dc` slot always
applies the Duel Commander list and needs the snapshot; `--banlist` is ignored there.

**Build and install:**

```bash
uv run python -m anvil.pool --format $SLOT build
```

```bash
uv run python -m anvil.pool --format $SLOT install
```

`build` prints the manifest, including every excluded deck and its reason; read that list before
moving on. It writes `$POOLDIR/pool-<version>.json`, the `.dck` files, and the `CURRENT` pin every
driver resolves. `install` copies the decks into Forge's deck store (`~/.forge/decks/commander/`
or `~/.forge/decks/constructed/`). The harness hash-checks the installed decks against the built
ones on every launch, so a stray edit in the Forge GUI cannot silently change your data.

**Embed.** Embed the pool's card text (once per pool; downloads `Qwen/Qwen3-Embedding-4B` the first time):

```bash
uv run python -m anvil.encoder embed --model qwen3 --format $SLOT
```

This writes `data/embeddings/<pool_version>-qwen3.safetensors`. The pool version is the
`ACTIVE` line of `uv run python -m anvil.pool --format $SLOT status`.

### 3a. A second Commander pool from Forge deck files: the `precon` slot

The `dc` slot's build rewrites `data/pool/CURRENT`, the pin every run resolves. A second
Commander pool that must not move that pin goes in the `precon` slot, which keeps its manifest,
decks and its own `CURRENT` under `data/pool/precon/`. Its source is a folder of Forge `.dck`
files, not MTGO exports: `decks/pc-NNN.dck` and a `deck-map.json` that gives each file a `name`
and a `year`. The precon benchmark's folder has that shape
(`scripts/precon_benchmark_decks.py --out data/benchmark/precons-178 --install
~/.forge/decks/commander/anvil-precons-178`).

```bash
uv run python -m anvil.pool --format precon build --source data/benchmark/precons-178
```

- **No ban list applies and nothing is fetched.** A deck is taken as printed: 100 cards, one
  commander or two. `fetch` and `banlist` refuse on this slot.
- **A deck keeps its file, bytes and name.** The manifest names it with the store folder
  (`anvil-precons-178/pc-000.dck`), which is the name a worker resolves under
  `~/.forge/decks/commander/`. `install` copies the folder there; it changes nothing when the
  benchmark's decks are already installed.
- **Every output carries the pool version in its name:** `pool-<version>.json`,
  `card-check-<version>.json` and `report-<version>.md`. The card check lists each card with no
  script at the fork commit and each card that carries an `AI:RemoveDeck` hint, by deck. A deck
  with an unscripted card is excluded and named.
- **`--no-pin`** writes the manifest and leaves the slot's `CURRENT` as it is.
- **The build refuses a folder that holds another format's pin,** so it cannot be pointed at the
  Duel Commander pool.

Embed with `--format precon`, and schedule games over the pool with `--pool --pool-format precon
--format Commander`. In a git worktree of Anvil, `ANVIL_POOL_DIR` names the main checkout's
`data/pool`.

**Held-out decks.** A deck held out of training stays in the pool, so its cards keep their rows
in the card table, and it is left out of the pairs training games are drawn from.

```bash
uv run python -m anvil.pool --format precon holdout          # six decks an era; --per-era N
```

- **The draw has no seed.** Within an era of the benchmark (2011 to 2020, 2021 to 2023, 2024 to
  2026) the decks are ranked by `sha256("<pool version>:<deck id>")` and the lowest are held out.
  It writes `holdout-<version>.json` beside the manifest, with the cards that are in no training
  deck.
- **A holdout on file is not rewritten.** The same draw is kept, and a different one is refused
  until the file is removed by hand: a holdout that moves after a training game was drawn from
  it is no holdout.
- **The harness draws pairs from one side with `--pool-decks`:** `all` (the default, which reads
  no holdout file), `train` (the held-out decks left out) or `heldout` (the held-out decks paired
  with each other). The run's manifest records the side and the holdout file's sha256.

**v2's names list.** When v2's seat names a card, it chooses among the pool's card names. Write
the list once a pool, and again whenever the pool is rebuilt:

```bash
uv run python scripts/pool_names.py --format $SLOT     # --check fails when the file on disk differs
```

This writes `pool-<version>-names.txt` beside the manifest, one name a line. A harness run whose
`--forge-args` turn v2 on (`-v2frame`, `-v2seat`) copies the list into the run as
`v2-names.txt`, records its sha256, and passes it to every worker as `-Danvil.v2.names`. To give
another list, pass `--v2-names <file>`. When no list is known, the harness says so, and a name
ask offers every card in Forge's database.

## 4. Generate the imitation corpus

Heuristic-vs-heuristic games with every decision recorded. `--bridge-seats 2` names a seat that
does not exist, so neither seat bridges and both play the stock Forge AI while the observation
log still captures every callback and the heuristic's answer.

```bash
uv run python -m anvil.bridge.harness launch --pool --pool-format $SLOT --format $GAME --games 4000 --games-per-pair 5 --workers 8 --bridge-seats 2 --obs --census --purpose bc-corpus --seed-base 20260901
```

The run lands in `data/runs/bc-corpus-<timestamp>/`. Sizes that worked: 4,000 games for a
mirror (Kryptic); 50,000–110,000 for our 1,700-card Commander pool. At 16 workers the heuristic mirror
runs about 60 games/min, so 4,000 games is about an hour (about two at the 8 workers above; raise
`--workers` toward your core count) and 30,000 is an overnight — launch it
through the run launcher (§7½) rather than leaving a terminal open. `STOP` in the run dir pauses
it; `resume` picks up at game granularity.

Ingest the run into a trajectory store:

```bash
uv run python -m anvil.store ingest data/runs/bc-corpus-<timestamp> --verify
```

It prints the store path under `data/trajectories/`.

## 5. Behavior-clone the heuristic

```bash
uv run python -m anvil.training.train --store data/trajectories/<store> --embed data/embeddings/<pool_version>-qwen3 --pool-manifest $POOLDIR/pool-<pool_version>.json --batch 32 --lr 3e-4 --warmup 500 --steps 200000 --pass-weight 0.1 --out data/training/bc-<name>
```

Those are Kryptic's settings on 4,000 games. On a larger corpus raise `--batch` toward 256 (the
default; a 24 GB card shared with a desktop OOMs at 512) and drop `--steps` toward one epoch.
The checkpoint is `data/training/bc-<name>/last.pt`; it carries the embedding and manifest
paths, so every later driver finds the pool through it.

## 6. Read it against the heuristic

The paired read: both seat assignments, argmax serve, the same seeds for both seats. A pairs file
is a tab-separated list of deck-name pairs; the corpus run wrote one you can reuse:

```bash
uv run python scripts/final_read.py --ckpt data/training/bc-<name>/last.pt --name bc-<name> --format $GAME --pool-format $SLOT --pairs-file data/runs/bc-corpus-<timestamp>/pairs.txt --games 1000 --workers 8 --skip-ante
```

2,000 games total gives ±1.1pp. Expect 35–47% at this point; that is where every
imitation-on-Forge pipeline lands, and it is the floor the loop climbs from. `--skip-ante` is
required: the luck correction needs a full-visibility critic trained on your pool.

## 7. Self-play

```bash
uv run python -m anvil.training.selfplay --name <name>-loop --ckpt data/training/bc-<name>/last.pt --iterations 25 --games 480 --seed-base 20260902 --format $GAME --pool-format $SLOT --heur-frac 0.5 --reask --penalty 0.01 --penalty-grouping first --chunk 10 --guard-veto-mult 4.0 --lr 1e-5 --rl-seg 64 --traj-per-step 4 --epochs 1 --arms-every 5 --arms-pairs data/runs/bc-corpus-<timestamp>/pairs.txt --rl-workers 4 --train-mem-floor-gb 8
```

What the flags mean, in the order you would change them:

- **`--iterations 25 --games 480`**: 480 games per iteration, half mirror, half vs the heuristic
  (`--heur-frac 0.5`). On a 4090 one iteration is ~25 minutes (generation ~1,400 s, training
  ~300 s), so 25 iterations is a night.
  The iteration's batches (mirror, each heuristic seat, the Monte Carlo share) run through one queue
  of worker slots, so the fleet drains once per iteration (`--gen-queue cells` is the older one
  launch per batch; the games are the same either way,
  [ADR-0134](../decisions/ADR-0134-m13-build2-one-queue.md)).
- **`--mc-frac 0.1`** (default 0): this share of each iteration's games is played against the Monte
  Carlo heuristic of §7a's table in place of the plain one, half per seat. Those workers run on a
  3 GB heap (`--mc-heap`), go first in the queue, and at most a quarter of the fleet holds one at a
  time (`--mc-max-active`). `--mc-props` sets the opponent's budget; the default is the 8-round one.
- **`--server-args '<flags>'`**: extra model-server flags for the loop's generation and arm servers.
- **`--reask`**: when the engine vetoes a chosen spell (unpayable, no legal target) the seat is
  re-asked with that option removed instead of passing. Keep it on.
- **`--penalty 0.01 --penalty-grouping first`**: the small cost on vetoed attempts that keeps the
  veto rate from drifting; `--guard-veto-mult 4.0` halts the run if it drifts 4× anyway.
- **`--guard-action rollback`** (default `halt`): what a guard breach (kl, entropy, veto,
  casts, Spearman, the share guards) does. `halt` is the registered response: the iteration is
  marked `REJECTED`, the loop exits 3 with `loop_state.json` unchanged and a human reads it.
  `rollback` rejects the iteration the same way, then continues from the last accepted checkpoint
  with the learner's lrs (`--lr`, `--trunk-lr`, `--value-head-lr`, `--pay-lr`) multiplied by
  **`--guard-lr-mult`** (0.5; the base lr floored at **`--guard-lr-floor`**, 1e-7). The multiplier
  rides `loop_state.json` (`lr_mult`) for the rest of the loop and never rises; the event is the
  row's `guard_rollback` (`iteration, rule, lr_before, lr_after, lr_mult`) and `loop_state`'s
  `guard_rollbacks`; the rejected iteration's games stay in the replay window (the accepted
  checkpoint played them) and the next iteration draws fresh seeds. A second breach within
  **`--guard-rollback-window`** iterations (5) of the last rollback halts as under `halt`. For
  the one-off kl echo on an unattended run; a breach that keeps coming back still stops the loop.
- **`--first-iter-gate on`** (the default): a check on how the model is served, read once, after the
  first iteration a launch completes. It halts as a guard does if the generation server declined
  any ask (the `fallbacks` in the iteration's `mu.jsonl.counts.json`; the bar is
  **`--gate-fallbacks`**, 0) or if training could not reproduce more than **`--gate-tripwire`**
  (10) of the recorded behavior probabilities. A sound serve path shows no fallbacks and 0 to 5
  tripwire violations. It halts under either `--guard-action`. Later iterations report
  `server_fallbacks=N` in the row's flags and do not halt.
- **`--arms-every 5`**: a 200-game read vs the heuristic every 5 iterations, per seat. It is a
  trend instrument (±2.5pp); do not quote it.
- **`--rl-seg 64`** bounds learner memory; raise it on a bigger card.
- **`--rl-workers 4 --train-mem-floor-gb 8`**: the two host-memory settings, sized here for a
  32 GB box. Each loader worker holds a little over 1 GB at a 12-store window, so the default of 12
  workers fits a 64 GB box (about 21 GB with the learner). The floor is a
  gate: the training step waits, with no timeout, while free memory is under it, so a floor above
  what your box ever has free (the default is 40 GB) stalls the loop at its first training step
  without an alarm. §7¾ has the sizing rule.

Checkpoints land in `data/training/<name>-loop/iter-NNN/train/last.pt`; the monitor is
`monitor.jsonl` in the loop dir (reward, entropy, KL, veto rate per iteration). `STOP` in the loop
dir exits cleanly after the current iteration.

### 7a. Optional: search as the behavior policy

The plain loop above is the proven path, and the one to run first. The search is the research
line of this project's milestone M12, closed 2026-11-16
([ADR-0126](../decisions/ADR-0126-m12-closeout.md)): it can make the games the loop learns from
better than the network would play alone, at about 5 times the worker time of a game
([M13 plan](m13-plan.md), "The facts it starts from"). What a lookahead is worth to the network that
uses it depends on the checkpoint and the engine: about +3pp in the five-week run's in-loop reads,
+1.2 ± 0.7pp and −0.05 ± 0.70pp in the two M13 controls
([review](../ops/neon-review-2026-12-05.md), 1.4). Training under it has taken the network *alone* from 53.8% to
62.1% against the heuristic over four weeks of box time (2,000-game reads; +9.5 ± 0.8pp on a
5,000-game paired read). It has not earned its cost where we tested it. From that run's plateau, an
84-hour arm without the search did not lose to the searched control: its checkpoint `iter-173`
scored 0.5131 ± 0.0039 head to head on 9,998 games, and a searched iteration took 1.20 hours
against 0.44 ([ADR-0139](../decisions/ADR-0139-m13-closeout.md)). A later checkpoint of the same
arm, inside a divergence spike, scored 0.4739 ± 0.0040 against the same opponent, so read more than
one checkpoint of an arm before you judge it. No arm without the search exists from a checkpoint
that was still improving, so whether the search taught during the four-week climb is not separated.
It has not been run outside this project, so start with a 20-game smoke.

**What it does.** At some of a seat's decision points, before choosing, the worker tries every
legal option on copies of the game and lets the network's value head judge where each one leads.
It is a one-step lookahead, not a tree search (not MCTS):

- **The option search.** At a searched window (the seat's own main phase, empty stack) every
  legal option is played out on a copy of the game. Each copy reshuffles the hidden cards the
  seat cannot see, so the search never uses information the player would not have. Play continues
  under the current policy until the seat's next such window, and the value head scores the
  position there. `-searchrolls` copies per option share their random draws, so options are
  compared on the same luck.
- **Acting.** The option the network would have played anyway (the *natural pick*) is always
  among those tried. If the best option beats it by at least the bar (`-searchact`, 0.10 in win
  probability), the seat plays an option sampled from the search's values (`-searchtemp`);
  otherwise it plays the natural pick.
- **The follow-up choice.** Many options lead straight into a second choice: a target, a mode,
  a tutor pick, an ordering. On the best few option paths (`-searchsurf`), the search also tries
  each answer to that first follow-up choice. The option is worth its best answer, and for the
  kinds in `-searchactkinds` the seat plays that answer too.
- **Choosing where to search.** Searching every window is expensive and most never change the
  pick. A small extra output of the network (the *allocation head*) predicts where the search
  would change the pick; only those windows are searched, plus a random 10% (`-searchfloor`)
  that keeps its training data honest. A checkpoint that has not trained the head yet (your BC
  checkpoint) searches every window until the loop has fit it.
- **What the network learns.** At a window where the search changed the pick, the training
  record is the search's choice: the policy is trained toward it, and the usual policy gradient
  runs on every window. The network you deploy plays alone. The search exists to make its
  training games better, and it never runs at play time.

**Words used below.** *Window*: a point where a seat is asked to choose. *Void*: an option the
copy could not play out (the engine refused it); it is skipped, not scored. *Surface*: one of the
follow-up choices above. *Leaf*: where a copy stops and the value head scores it.

**Turn it on** by adding `--search-recipe` to the §7 command, with our recipe. The full flag
string of our recipe of record (the search recipe plus the loop's value-head settings,
[ADR-0123](../decisions/ADR-0123-big-run-launch.md), with the departures of
[ADR-0135](../decisions/ADR-0135-m13-build3-arms.md)) is printed in
[recipe-of-record.md](../generated/recipe-of-record.md), flag by flag and as one command line. It is
generated from the loop command in `scripts/m13_arms.sh`, arm `control2`
(`uv run python scripts/recipe_dump.py`), so it cannot trail the script.
That script also takes untested recipe changes as switches, each off unless named as a `+name`
argument, so one arm changes one thing against a control. None has been run as an arm.

| Switch | Loop flag it adds | What it changes |
|---|---|---|
| `+abil` | `--train-abilities` | the trainer loads the ability table the servers serve, so the text projections train; without it they stay at zero. `+abil=<lr>` also gives `cand_abil_proj` its own learning-rate group (`--abil-lr`) |
| `+surf` | `--surf-distill-frac 0.05 --surf-distill-carry-w` | the served surface heads train on the search's follow-up rows at a share of the policy loss; needs `+abil` and a searched arm |
| `+optstate` | drops `--no-opt-state` | AdamW's moments carry across accepted iterations (`opt_state.pt` beside `last.pt`; a rollback clears them). The loop carries them by default; the arms script turns that off unless this switch is named |
| `+detach` | `--alloc-stopgrad-trunk` | the allocation head's loss stops at the trunk |
| `+penalty0` | `--penalty 0` | no cost on vetoed attempts; a reward change, so start a fresh replay store |

`rl.py --abilities <stem>` is the trainer's own flag: it loads an ability table only when the flag
names one, and a table named in a checkpoint's config is not a default.
`scripts/big_run_chain.sh` is the chain of our five-week run, which closed 2026-11-16. Nothing runs from it now, and it stays as
the reference for a run of several segments: one loop, stopped at each segment's end by
`--wall-hours`, read there, and resumed by `anvil.runs relaunch`. Its paths and checkpoints are
ours, so copy its shape and not its values. Two companions sit beside it:
`scripts/big_run_confirm_read.sh` is the paired read that confirms a promotion (5,000 games per checkpoint), and
`scripts/big_run_post5_reads.sh` is the pair of reads taken at the run's end (a head-to-head
against the warm start, and the final checkpoint on the confirming read's seeds). The chain's own
close step (`CLOSE=1`) was not used at the run's end.
The search recipe's one definition
is `scripts/recipe.sh` (`RECIPE`; also `SHALLOW` and `DEEP`, the other arms of an earlier comparison), which
the chain scripts source. Its flags and values are the search table of
[recipe-of-record.md](../generated/recipe-of-record.md); pass them as one quoted string after
`--search-recipe`, as the command line on that page does.

The driver adds the allocation head's flags itself (`-searchalloc <threshold> -searchfloor 0.1`,
the threshold re-derived each iteration from the serving checkpoint; `--search-alloc off` searches
at the uniform rate instead). It also records the search's rows into each iteration's store
(`search.jsonl`) and turns on the trainer's search terms (`--distill-frac` 0.05, `--alloc-frac`
0.02). `--jar <path>` pins one Forge jar for the whole run. The jar does not bring its card scripts: workers run in `$FORGE_DIR/forge-gui` and read that checkout's scripts, profiles and strings. A jar names its commit in its manifest since `6b04b31fa6` (an older snapshot has a `.commit` file beside it), and the harness and `run_forkcheck.sh` refuse a jar that is not the commit of the checkout at `FORGE_DIR`, a jar built from a dirty checkout and a jar that names no commit. So for a jar of another commit point `FORGE_DIR` at a worktree at the jar's commit; `--allow-jar-mismatch` (`ANVIL_ALLOW_JAR_MISMATCH=1` for a script) runs it anyway and writes both commits and the reason into `run.json`. `uv run python -m anvil.bridge.harness.jarid <jar> --forge-dir <checkout>` prints what a jar is. Since `04b0f0696d` a jar plays one seed the same way at every launch, and a research game does not use the AI's own five-second wall-time limit; `ANVIL_EXTRA_JVM_OPTS=-Danvil.aitimeout=5` restores it, at the price of that repeatability. Leaving out `-search` gives a game path
identical to the plain loop, byte for byte.

**How to tell whether it is helping.** With a recipe the loop's periodic arms read twice
(`--arms-lookahead on`, the default): the network alone and the network with the search. The
network-alone number is the one that matters. If with-lookahead climbs while network-alone stays
flat, the search is not teaching, and its extra cost is wasted. Confirm with the §8 paired read,
which reads the network alone. `search_join.json` beside each iteration's checkpoint shows how
many windows were searched and acted on.

**The flags.** Every `-search*` flag is a flag of the Forge worker, passed through
`--search-recipe`.

| Flag | Default | What it does |
|---|---|---|
| `-search` | off | turn the search on for every model-played seat (`-searchseats <csv>` names seats; a heuristic seat named there is searched too, a control) |
| `-profiles <csv>` | `Cautious,Default,Experimental,Reckless` | not a search flag: the AI profiles each seat's profile is drawn from (seeded), passed through `--forge-args`; a named profile that is missing is fatal |
| `-mc on\|max` | off | not a search flag: upstream's Flat Monte Carlo for heuristic seats, passed through `--forge-args` ([ADR-0129](../decisions/ADR-0129-m13-monte-carlo-opponent.md)). `max` is the desktop mode on its wall clock. `-mcseats <csv>` names the seats (default: those outside `-bridgeseats`); `-mcprops K=V,...` overrides profile properties for them (the count budget of record is `count_props 8` in `scripts/m13_mc.sh`); `-mcdecisions [<jsonl>]` writes one row per decision; `-mcclock <s>` (1800) extends the wall crash guard. Count-budget games need a 4 GB heap |
| `-searchrate p` | 1.0 | search each candidate window with probability p (seeded) |
| `-searchrolls R` | 1 | copies per option, with shared random draws across options (2 in the recipe) |
| `-searchopts N` | 0 = all | cap on the options tried |
| `-searchmana` | off | also try pure mana abilities (58% of candidates when on, nearly all void) |
| `-searchleaf next\|eot\|h<N>\|end` | `next` | where a copy stops: the seat's next window (measured as the best judge) / end of turn / N turns later / the game's end (the actual result, no value head) |
| `-searchact bar` | off | the acting rule: act where the best option beats the natural pick by ≥ bar; absent = record only, never act |
| `-searchtemp T` | 0.025 | how sharply the acted option is sampled from the search's values (0 = always the best) |
| `-searchsurf B` | 0 | on the top-B option paths, also try each answer to the first follow-up choice (tutor / discard / mode / order / scry / damage / target) |
| `-searchsurfcap C` | 12 | answers tried per follow-up choice (8 in the recipe) |
| `-searchactkinds <csv\|all>` | none | follow-up kinds whose best answer the seat also plays (the recipe: `entity_one,entity_set,mode`); payments are never acted |
| `-searchalloc tau` | off | search only where the allocation head's P(the search would act) ≥ tau; off = the rate alone |
| `-searchfloor f` | 0.1 | the random share of windows searched regardless of the head |
| `-searchdeep B` | 0 | a second, deeper look (two turns, 4 copies) at the natural pick + top-B options when the first margin is close (in [`-searchdeeplo` 0.02, bar)); needs `-searchact`; ≈ 2.8× the time per game |
| `-searchpay B` / `-searchpayleaf` | 0 / `eot` | also try the ways to pay for the top-B options (recorded for study, never acted) |
| `-searchrollsalt <long>` | 0 | vary the copies' random draws between runs |
| `-searchclock s` | 900 | wall-clock allowance per searched game (raise it for `h<N>` / `end` leaves) |
| `-searchvoidskip 0\|1` | 1 | do not retry an option whose first copy voided |
| `-searchvoidrescue` | off | record-only: re-try a voided option with the heuristic's plan and record its value |
| `-Danvil.search.leakcheck=window\|copy\|off` (a JVM property, through `ANVIL_EXTRA_JVM_OPTS`) | `window` | the copy-leak guard: the game's observed state is compared before and after each window's copies; a difference is one `[search] LEAK` line in the worker's log, a `searchLeak` census row and a count in the worker's tally (`search_leaks`). `copy` also checks after every copy and names it ([ADR-0133](../decisions/ADR-0133-m13-search-copies-leak.md)) |

`uv run python -m anvil.store search-rows <run-dir>` backfills search rows into a store ingested
before that command existed. The design and the measurements behind all of this are the design doc
[§3e](anvil-design-v2.md#3e-search-as-the-behavior-policy-m12-adr-0101--adr-0118).

**The fleet (search runs).** One model server is one Python process and saturates at about twelve search workers.
Run `uv run python -m anvil.bridge.server --servers N ...` to start N servers on consecutive ports
and give the harness the matching list, `--bridge grpc:localhost:P,grpc:localhost:P+1,...`; chunks
are assigned round-robin. Pin N = ceil(workers / 12) and keep workers under your core count (24 on a
32-core box; 32 runs games 2.5× slower). The recipe of record on a 7950X + 4090 is 24 workers × 2
servers ≈ 300–350 games/hour searched; `selfplay.py` derives N from `--workers`. A third
server does not help with the search off either (about 2,000 games/hour on two or on three,
[ADR-0134](../decisions/ADR-0134-m13-build2-one-queue.md)). A server refuses to start on a port that is already
listening: gRPC would let two servers share it, and each would answer part of the run. The loop waits up to
30 seconds for the fleet it has just stopped to release its ports before it refuses them. The servers print a
per-minute `[server] stats` occupancy line while they are being asked, one `stats: idle` line when
they go idle, and nothing until work resumes; the harness prints its `n/N` progress line only when
the count moves. Both logs sit under the launcher's stall check, so a line there means something
happened. A `YIELD` file in a run dir stops new chunks from
launching without asking workers to exit (a foreign GPU job does the same automatically on a run with a
model server, and on any other when it is launched with `--yield-gpu`), and the
load — workers × servers — is part of any search run's recipe: a paired read pins it on both arms.

**The target mask ([ADR-0122](../decisions/ADR-0122-union-target-mask.md)).** Every
priority option in a recorded window carries its legal-target union, and the model server points the cast
decoder only inside the chosen option's set. Nothing to configure: a store without the field reads as before,
and the server records which rule it applied in the mu row so the trainer recomputes under the same one.
`--no-target-mask` serves the decoder unmasked (a control arm); `--prune-unfit` also drops options the engine
says cannot fit (no legal target for a required one; default off, not combined with `--sched-binding`);
`-Danvil.tgtmask=off` in `ANVIL_EXTRA_JVM_OPTS` makes the fork withhold the field.

## 7½. Running the long steps unattended

Steps 4, 7 and 8 take hours. Do not run them as foreground commands in a terminal you might
close, and do not hand-roll `nohup` wrappers: launch them through the run launcher, which is the
whole unattended-run checklist in one command (ADR-0107).

```bash
uv run python -m anvil.runs launch --name mydecks-loop --dir data/training/mydecks-loop --stall-min 60 \
    --launched-by "$MY_SESSION" -- \
  uv run python -m anvil.training.selfplay --name mydecks-loop --ckpt data/training/bc-mydecks/last.pt ...
```

The trailing `...` stands for the rest of the §7 command. `--launched-by` names the Claude Code
session that should hear about the run's events: `'<name> [<ref>]'` as ListAgents prints it to that
session. Leave the flag out when no session is doing the work.

It detaches (the command survives your terminal and your session), unbuffers the child's output
into `<dir>/run.log`, runs it at low priority, records the run's state as it goes, and prints one
line naming what it armed:

```
[runs] LAUNCHED mydecks-loop: state ~/.local/state/anvil/runs/mydecks-loop.json (running, pid 41213), log .../run.log, stall alarm 60 min on data/training/mydecks-loop, sinks queue+desk, check-in claude (self-test OK, 3 s), looks at 10 and 30 min, then every 5.5 h, relay to <name> [<ref>], memory watchdog: ARMED -> data/training/mydecks-loop/memory.jsonl
```

While it runs, the launcher's supervisor watches the run's own directory: no new file for
`--stall-min` minutes raises a `stalled` alert, a fresh file after that raises `recovered`, and
the exit raises `done` or `failed` with the exit code and the last lines of the log. The
launcher's own files in that directory do not count as progress (the memory sampler's
`memory.jsonl`, `supervisor.log`); `heartbeat.json` does. A run that
dies in its first ten seconds is a recorded failure, not a silent absence. The reads:

```bash
uv run python -m anvil.runs status            # every run: running / stalled / paused / done / failed / gone / orphaned
uv run python -m anvil.runs alerts --unacked  # what you have not seen yet
uv run python -m anvil.runs wait --name mydecks-loop   # block a script until it ends: exit 0 done, 1 failed, 2 gone, 4 paused, 5 orphaned
uv run python -m anvil.runs tick --name mydecks-loop   # read-only: the newest file the stall check counts, and its age
uv run python -m anvil.runs ack --all
uv run python -m anvil.runs pause --name mydecks-loop --wait   # STOP for the loop (never its live generation); records `paused`, no FAILED push
uv run python -m anvil.runs relaunch --name mydecks-loop       # the same command again, in place; the loop resumes its state
```

A command that exits within 8 seconds of its launch fails at the launch line (`[runs] FAILED AT LAUNCH`, exit 1) with the log's tail; `--settle-sec` sets the window.

A launch beside a live run is refused while the box has under 8 GB of memory available
(`$ANVIL_LAUNCH_MEM_FLOOR_GB`; 0 turns the check off). Pass `--low-memory-ok` to launch anyway. The sweep's own resume
of a run is not refused.

A timing you mean to compare against another is launched with `--quiet-box`. The launch is refused
unless the box is idle (no other launched run, 1-minute load under 2). While it runs, other launches
are refused and the pre-push hook waits, so a test run cannot land on the measurement.

For a maintenance reboot: `pause --wait`, update, reboot, `relaunch`. A run launched with
`--resume-on-gone` is relaunched by the sweep timer itself when it finds the supervisor dead and
nothing of the run alive (a power loss, a hard reset, an OOM kill of the run), up to `--resume-max`
times (the count starts over whenever you `relaunch` by hand), so after such a reboot your only
step is the login. A reboot you ask for without `pause` first is not resumed: the supervisor is
told to stop, passes the signal to the command and records `failed` with the signal's name. A job that is idle on purpose (the harness yielding the GPU to another job, the learner
parked on a VRAM cotenant) writes `heartbeat.json` in the run dir so the stall alarm stays quiet.
`selfplay.py --wall-hours H` stops a loop between iterations once its accumulated box time
(summed across pauses) reaches H and runs the closing reads; time the harness spent yielding the
GPU to another job, in generation or in an in-loop read, is not counted, and an interim paired read is skipped once the budget is
reached. `pause` writes STOP to the loop's root only — a running generation finishes and the loop
stops at its iteration boundary (`--scope all` stops every watched dir, a live generation included). A
generation or in-loop read stopped part-way (`pause --scope all`, a kill, a reboot) is resumed at the game on
`relaunch`: finished games are kept, unfinished ones replayed, and a stopped training step restarts ([ADR-0136](../decisions/ADR-0136-m13-game-level-resume.md)). The
loop's log stamps every phase line, and a yielding harness marks its progress line. The generation line and
the monitor row (`gen_tail`) say how long the queue waited after 95% of its games had finished and name the
slowest game (its batch, length, and whether a clock or cap ended it). A game that reaches the
game clock while a foreign GPU job is detected is played again when the yield is over: its first copy moves to
`set-aside/` in the worker's dir, and `yield-replays.jsonl` in the run dir lists it. In a run with rollouts, drills,
labels, a census or fork frames it is voided instead: its status reads `yield_clock`, the learner skips it, and
`yield-draws.jsonl` lists it (ADR-0135, addendum 11-25).

Two value-head instruments ride every loop
([ADR-0118](../decisions/ADR-0118-value-head-drift-under-the-loop.md)): each iteration's checkpoint
is scored on the frozen state-ranking holdout (`--state-bank`, CPU, ≈ 25 s; the row is in
`monitor.jsonl` and the battery's curves) with a collapse floor (`--guard-spearman-floor 0.15`,
0 = off), and `--value-anchor data/runs/m12-build1` adds the Build 1 replay term to the trainer so
the head stays on rollout truth (`--anchor-weight`, `--anchor-families state,leaf`). Both need the
Build 1 banks, which are ours — without them the row is skipped and the anchor is off.
The anchor has a draw budget and a memorization meter
([ADR-0124](../decisions/ADR-0124-anchor-bank-refresh.md)): `--anchor-every K` runs one bank mini-batch every K optimizer steps (1 = every
step, the default, which memorized an 8,403-row bank in ≈ 25 iterations; size K so one
iteration's draws stay under a quarter pass of the bank), and with the anchor on the state-ranking row
also scores a fixed sample of the anchor bank's training rows (`train_spearman`, `gap` = train −
holdout; `value_pretrain eval --split holdout,train` is the same read by hand, `--split all` scores every
row). `--guard-anchor-gap 0.15` (0 = off) is a PAUSE line, not a guard: a gap above it accepts the
iteration, then stops the loop before the next one (a self-written `STOP` the next `anvil.runs relaunch`
clears; the reason in `PAUSE-iter-NNN.txt` and the row's `pause`), and the line re-bases 0.05 above the
pausing gap so a relaunch does not pause again on the same reading.
Two gates stand before each training step, both on by default and both charging their wait to the
yield ledger rather than the wall: the GPU gate (`--no-gpu-wait` skips it) waits while a foreign
compute process holds the card under the harness's own yield rule, except that a graphics client such as
the compositor counts by its memory alone (the trainer CUDA-OOMs inside another
job's VRAM — its elasticity is forward-only), and the host-memory gate (`--train-mem-floor-gb 40`,
0 = off) waits while `MemAvailable` is under the floor (the learner holds ≈ 35 GB of host RSS at a step
with `--rl-workers 4`, and another large process beside it can run the box out of memory). The seconds
land in the iteration's `yield.json` as `train_wait_s` / `mem_wait_s`.

The row can carry a **second holdout** (the ADR-0124 addendum): `--state-bank-run <dir>` names a
FROZEN bank drawn from the run's own games and scores every checkpoint on it too, into `spearman_run` /
`se_boot_run` / `n_run` beside the Build 1 fields (its own file, `state-ranking-run.json`, per iteration), with
the bank's contested rows (rollout winrate in (0.2, 0.8)) as `spearman_run_contested` / `se_boot_run_contested` /
`n_run_contested` (the pooled row is carried by decided states; `value_pretrain eval --split
holdout,contested` reads both by hand); the
Build 1 row stays the continuity line and this one says whether its movement transfers to the states the run
plays. Nothing trains on that bank — never name it in `--value-anchor`. `--guard-spearman-run-floor F` (0 = off,
the default) is the same collapse floor on that row, set at a segment boundary to the boundary read minus two
SE. The bank is built at a boundary on a quiet box by `scripts/run_holdout_bank.py` — `label` plays the
loop's game mix under the close checkpoint in the fork's rollout-label mode (≈ 2,000 labels at K=8 ≈ 3
box-hours), `sample` draws the states stratified by turn × phase into the Build 1 bank's on-disk form
(`value_pretrain bank-run`), `read` gives the boundary value — and is never regenerated mid-segment (its
labels depend on the labelling checkpoint). The procedure is
[run-holdout-bank-read.md](run-holdout-bank-read.md).
`--value-stopgrad-trunk` (the second step of ADR-0119's value-recipe ladder) makes the value head read a detached trunk
read-out, so every value-side term trains the head alone and the trunk is the policy's; the
gradient-norm row's `gn_v` / `gn_anchor` read 0 under it. Off by default. With it, two lr groups keep
the optimizer's step comparable: `--trunk-lr` for everything upstream of the detach (the value gradients
leaving the trunk otherwise hand its whole AdamW step to the policy; 3e-6 against a 1e-5 trunk restored
the un-switched kl_mu in our measurement) and `--value-head-lr` for the head that now trains alone (1e-4).

Alerts land in `~/.local/state/anvil/alerts.jsonl` and, as side effects, on a desktop toast
(`notify-send` on Linux, `osascript` on macOS). To reach your phone set `ANVIL_NOTIFY_CMD` to any
executable that takes `<title> <message>`; with [ntfy](https://ntfy.sh) that is a two-line script:

```bash
#!/bin/sh
curl -s -H "Title: $1" -d "$2" https://ntfy.sh/<your-topic> > /dev/null
```

**The LLM check-in.** With the Claude Code CLI installed and logged in (`claude login`), the
launcher's supervisor answers its own alerts: on `failed`, `stalled`, `gone`, `orphaned` and a `done` after
more than an hour it runs a short headless `claude -p` session (read-only tools) that pushes one
notification to your phone, messages the Claude Code session named by `--launched-by` (without
the flag, the newest session on the machine whose title mentions Anvil), and acks the alert. A run you `pause` raises no check-in. The launch runs a short self-test first (one headless call) and says so in the
coverage line (`check-in claude (self-test OK, 3 s)`); if the CLI is missing or its login has
expired the line says `check-in NONE — ...` and an alert records it, so you know at launch that
nobody will answer. Every `relaunch` resolves and self-tests the check-in again from the mode the
run was launched with, so one expired login does not turn it off for the run's life
(`relaunch --checkin auto|claude|none` changes the mode). `--checkin none` turns it off; `--watch 'data/runs/<name>-*'` adds artifact
roots to the stall check for a chain whose arms write outside its own dir.

If the machine loses power or the run is killed outright, the run's state says `running` with a
dead pid; `uv run python -m anvil.runs sweep` marks it `gone`, alerts and checks in, and
`uv run python -m anvil.runs install-sweep` puts that on a systemd user timer every ten minutes
(a cron line elsewhere). [docs/ops/run-checkin.md](../ops/run-checkin.md) keeps the read-only
prompt as a fallback for a machine with the desktop app but no CLI. `--memory-max 20G` caps the
run's scope (the command and its supervisor) through `systemd-run` on Linux and is ignored with a note elsewhere. `STOP` files still
work: the driver exits cleanly and the launcher records `done`.

If only the supervisor dies and the command lives on, the run is `orphaned`. The sweep records
that, alerts once and checks in, and starts nothing: a relaunch would be a second copy of the run
beside the first. `launch`, `relaunch` and `pause` refuse an orphaned run and print the way out,
which is also in the alert: stop the command (`systemctl --user stop anvil-<name>-<pid>.scope`,
the unit the message names) or let it finish, then `relaunch`. Nothing watches an orphan for a
stall or records its exit code. When it exits the sweep marks it `gone` and does not resume it,
even under `--resume-on-gone`, because nobody saw how it ended. If you stopped an orphaned loop
with a `STOP` file you wrote by hand, delete that file before the `relaunch`.

A self-play loop also holds a lock on its own directory, `data/training/<name>/loop.lock`, for
as long as it runs. A second `selfplay.py` on the same `--name`, however it was started, prints
who holds the lock and exits with code 75 before it reads or writes anything there.

### 7¾. Memory on a long run

Two things the launcher does for you, one you size yourself, and the watchdog run by hand:

- **A detached run arms the memory watchdog.** Every detached `anvil.runs launch` (and relaunch) starts the
  memory sampler + watchdog user unit (`scripts/memory_sampler.sh`: a JSON line of the box's memory every
  20 s in the run dir's `memory.jsonl`, and a learner whose box runs out of memory is terminated with its
  loader workers before oomd acts) unless it is already armed by a run that is still live; the coverage
  line says `ARMED`, `active (armed by <run>)` or why not. `--no-memsampler` skips it for one launch,
  `ANVIL_MEMSAMPLER=0` for an environment without systemd (a Mac). The unit is transient — it dies with a
  reboot, which is why the launcher and not a hand arms it.
- **A detached run gets its own cgroup.** `anvil.runs launch` puts the supervisor and the command together
  in one `systemd-run --user` scope, `anvil-<name>-<supervisor pid>.scope`, with `ManagedOOMPreference=avoid`.
  Both outlive the terminal or desktop session that launched them, and both outlive the sweep timer's
  service when the sweep is what relaunched the run. `systemd-oomd` prefers other things when it acts on
  memory pressure, and a kill of the scope takes supervisor and command together, which is what lets the
  sweep resume the run. `uv run python -m anvil.runs stop --name <run>` stops a run outright: it stops
  the scope and the run reads `paused`, so `relaunch` resumes it and no alert fires. A bare
  `systemctl --user stop <that scope>` also stops it and records `failed` with `SIGTERM`. The mark does not
  count for a swap-limit kill (oomd honours it there only on root-owned cgroups, and a user scope is not
  one): on that path the memory watchdog below is the defence, and only while a learner is up.
- **Generation holds new workers when the box is short.** The harness starts no new worker while
  available memory is under 4 GB (`ANVIL_GEN_MEM_FLOOR_GB`; 0 turns it off) and resumes a gigabyte
  above it. Live workers finish; the held time is in the run's yield ledger.
- **Size `--rl-workers` by memory, not cores.** At the self-play loop's 12-store replay window the
  learner holds about 7 GB and each DataLoader worker a little over 1 GB, so 12 workers, the default,
  peak near 21 GB ([ADR-0134](../decisions/ADR-0134-m13-build2-one-queue.md); before it a worker held about 7 GB
  and 12 needed 90). A step that swaps is slower than a step with fewer workers.
- **A memory watchdog beside the loop.** `scripts/memory_sampler.sh <out.jsonl> 20` (run it as a user
  unit; the header shows how) samples the box and the run's process classes every 20 s and, when
  available memory stays under 2 GB for two samples while a learner is up, terminates the learner and its
  worker tree before the box thrashes. The iteration's training step reruns on the next relaunch. A chain
  script can absorb the trip itself: `scripts/big_run_chain.sh` halves `RL_WORKERS` when it finds the trip
  marker (`WATCHDOG-TRIP` in the run dir) and reruns the loop.

## 8. Read the result

```bash
uv run python scripts/final_read.py --ckpt data/training/<name>-loop/iter-024/train/last.pt --name <name>-i24 --format $GAME --pool-format $SLOT --pairs-file data/runs/bc-corpus-<timestamp>/pairs.txt --games 1000 --workers 8 --skip-ante
```

Read every 5–10 iterations with this, not with the arms. Kryptic's mirror: 55.2% at iteration
25 (n = 1,000, ±1.6). Our pool: parity at iteration ~20 of the first recipe, 53.5% after the
drill work, and 62.1% ± 1.1 after four weeks of the search loop of §7a (all on the current engine,
network alone). We know of no other Forge project reporting much past 55% against the heuristic
with a network alone.

How a read scores a game (`anvil.evals.game_score`; ADR-0135, late addendum of 2026-11-30): a win is 1 and
a loss 0; a draw the rules produced is one half; a game the window cap or the clock ended is not a win;
a crashed game or one voided by GPU yield is left out. `arms_report.py` and `paired_arms.py` both print
the capped count and the figure with capped games at one half beside it. A paired comparison covers
every game that is void on neither side.

To read one checkpoint against another instead of against the heuristic, use the head-to-head read.
Both seats are bridged and one server answers them, each seat from its own checkpoint
(`--seat-ckpt` on the model server). The score is checkpoint A's over both seat assignments, with a
draw as one half:

```bash
uv run python scripts/h2h_read.py --a data/training/<name>-loop/iter-024/train/last.pt --b data/training/<name>-loop/iter-004/train/last.pt --name <name>-i24-vs-i4 --format $GAME --pairs-file data/runs/bc-corpus-<timestamp>/pairs.txt --games 1000 --workers 8 --seed-base 20261115
```

The two checkpoints must serve the same decision surfaces. The read is network-alone only.

Both reads run their two seat arms through one queue of worker slots, so a read drains once.
`--cells` gives the older one launch per arm, and `final_read.py --quiet` drops the completion
notification for a smoke (a failed read still notifies).

`final_read.py --resume` makes a read restartable under a launcher. Run again with the same arguments,
it reuses arms that are complete and starts no server, or it finishes short arms from where they
stopped. A read whose identity differs from the first launch's (kept in
`data/runs/<name>-read.identity.json`; §8b says what it holds) starts a fresh read. With `--resume`, a
read whose arms are still short when generation ends exits 3 and does not notify.

Workers run on a 2 GB heap. A read whose games roll out deep (a Monte Carlo opponent, a rollout leaf) can
exhaust it; pass `--heap 4g` to `final_read.py` and size workers times heap against the box's memory.

**Reading on decks outside the pool.** A checkpoint carries its own card table. A card that is not in
it is served as "no card", the row hidden cards use, and nothing reports it. To read a checkpoint on
other decks, extend its table first. This adds each new card's text and features and trains nothing
([ADR-0130](../decisions/ADR-0130-m13-held-out-precon-read.md): 0.28 as served against 0.41 extended,
on Commander precons):

```bash
uv run python scripts/m13_precon_table.py --ckpt <ckpt> --names <one card name per line> --tag <tag> --out-dir <dir>
```

It writes `<dir>/ckpt-<tag>-<hash>-idnull.pt`; pass that to `--ckpt`. Extend the ability table for the
same cards with `forge anvil -abilities` and `scripts/extend_ability_table.py`, and pass it through
`--server-args '--abilities <stem>'`. Decks go under `~/.forge/decks/commander/`; a subfolder works
in a pairs file.

The Commander precon benchmark's own decks come from `scripts/precon_benchmark_decks.py` (178 decks,
written as `pc-NNN.dck` with a map that names each). `scripts/precon_strength_report.py` turns a
heuristic mirror on them into a rating per deck, so a read can be set beside what the heuristic
would win with the same decks. Each row of a run's `games.jsonl` names the seat that played first
(`first`).

**Replaying a stored game.** A served game does not reproduce from its seed and checkpoint: the
server's batch numerics move an answer now and then. A served run with `--obs` therefore records an
answer tape in each game's frame: every answer the game took from the server, and every search
verdict that changed it. `scripts/tape_replay.py` replays games from their tapes with no server and
no GPU, and compares each replay with the stored game record by record:

```bash
uv run python scripts/tape_replay.py data/runs/<run> --games 20 --out data/runs/<run>-replay
```

It draws 20 taped games, runs the run's own jar under each worker's own flags with
`-b tape:<file>`, and writes `replay-report.json`. A replayed game takes about two seconds. Pass
`--indices <i> <j>` for particular games and `--jar <jar>` for a later fork build that is
behavior-identical on the game path. `--no-tape` on the harness turns recording off. A replay
keeps the run's search flags: the search does on the replayed game what it did on the live one and
plays no copy ([ADR-0132](../decisions/ADR-0132-m13-build1-forced-decision-replay.md)).

### 8a. Optional: diagnostic instruments

These three answer "why is the loop not improving" and none is needed for a normal run. Each was
built for one measurement of ours and is exploratory: we have used them and have not made them
part of any gate.

**The gradient probe.** `rl.py --grad-probe <file>` runs the trainer's own loss over its stores at a
fixed checkpoint, takes no optimizer step, and writes per-bucket gradient sums. `--out` is still
required and gets no checkpoint. Pass the other `rl.py` flags as the loop passed them for the
iteration you are probing (the loop prints each command it runs as a `[selfplay] $` line).

```bash
uv run python -m anvil.training.rl --store <store>[,<store>...] --ckpt <ckpt> <the iteration's rl.py flags> --out <dir> --grad-probe <dir>/probe.pt --grad-probe-term pg --grad-probe-buckets 40 --grad-probe-save-sums trunk
uv run python scripts/grad_probe_report.py <dir>/probe.pt
```

The report prints, per parameter group, the squared norm of the mean gradient, the per-trajectory
variance around it, and how many trajectories two independent batches need before they agree. The
groups are the trunk, the input encoders (`inputs`), the value head, the priority choice (`prio`),
every other policy head (`other_heads`), the two together (`heads`) and the auxiliary plan heads with
the retired scheduler's modules (`aux`); `--groups '*'` prints every stored module too. A report from before 2026-12-17 printed everything outside the trunk as `heads`,
which is `not_trunk` now. A
mean within two standard errors of zero says the iteration's update is mostly noise there. On our
plateau checkpoint the trunk read 0.3 standard errors from zero on 7,677 trajectories
([ADR-0139](../decisions/ADR-0139-m13-closeout.md)).

| Flag | Default | What it does |
|---|---|---|
| `--grad-probe-term total\|pg` | `total` | probe the per-trajectory loss as trained, or the policy-gradient term alone |
| `--grad-probe-buckets N` | 8 | buckets per store; both seats of a game share a bucket |
| `--grad-probe-pool-stores` | off | bucket by game index alone, for stores that play the same seeds several ways |
| `--grad-probe-lambda L` | off | the advantage is GAE(L) on the value head's own values, on-policy rows only; 1.0 is the outcome minus the value |
| `--grad-probe-save-sums <group>` | off | also write one group's bucket sums, so two probes of the same games can be crossed |
| `--grad-probe-dump-values <jsonl>` | off | one row per trajectory: the head's value, phase and active-player flag at every window, and the reward |
| `--grad-probe-vshift-file <json>` | off | with `--grad-probe-lambda`: subtract a per-cell shift (`'<phase>:<is_ap>'`) from each value before the advantage |
| `--grad-probe-adv-file <json>` | off | replace the advantage with a constant per trajectory from a table; compare it with a probe run at `--penalty 0` |

`scripts/grad_probe_cross.py A/probe.pt B/probe.pt` asks whether two estimators' mean gradients
point the same way. Both probes need `--grad-probe-save-sums` on the same stores and bucketing.

**A full-visibility critic with a multi-step target.** `anvil.training.finetune_value --full-vis
--trainable all --store-glob '<stores>'` trains a critic that sees both hands; its policy heads are
not usable, so never serve it. Trained on outcomes alone, a critic can be calibrated and still
move from one window to the next. Two flags address that:

| Flag | Default | What it does |
|---|---|---|
| `--td-weight W` | 0 | the target is (1 − W) × outcome + W × a truncated λ-return over the same seat's following windows, valued by a target network; 0 is the outcome alone |
| `--td-lambda` | 0.9 | λ of that return |
| `--td-horizon K` | 8 | the following windows the return reads; past the seat's last window it takes the game's outcome |
| `--td-ema` | 0.999 | decay of the target network, a moving average that starts at `--ckpt` |
| `--cap-as-loss` | off | keep games that ended without a winner, scored 0 for both seats as `rl.py` rewards them; evals then report all games and decisive games |

In our one run (`--td-weight 0.5` with `--cap-as-loss`) the critic kept its ranking and its
window-to-window movement fell by about a third, short of the half we had set as the pass line
([running record](m13-running-record.md), 12-10 00:50). That run changed both flags at once.

**The action-value gate.** `scripts/qhead_gate.py` fits a per-option value head on a frozen policy
checkpoint and asks whether it ranks two options as rollouts do. It has three subcommands, run in
order: `values` caches a critic's value at every window of a set of self-play stores, `fit` trains
the head, and `score` compares it with rollout truth.

```bash
uv run python scripts/qhead_gate.py values --store-glob '<self-play stores>' --cache <dir>/values
uv run python scripts/qhead_gate.py fit --store-glob '<self-play stores>' --cache <dir>/values --target lam --out <dir>/fit-lam
uv run python scripts/qhead_gate.py score --head <dir>/fit-lam/head.pt --out <dir>/gate
```

Its defaults (the policy, the critic, the ability table and the truth set) are paths in our data
tree, so pass your own; `--help` on each subcommand lists them. The truth set is a run of forced
option pairs, which needs the fork's `-forcebranch` pair mode
([running record](m13-running-record.md), 12-08). In our run the head ranked pairs no better than
the policy's own log-odds (+0.117 ± 0.049 against +0.172 ± 0.040 on 466 points).

### 8b. Optional: distilling the lookahead into the network

These scripts run the lookahead-distillation pilot ([plan](v2-lookahead-pilot.md); its rules are in
`docs/data/arms/v2-lookahead-pilot.yaml`). They follow our paths and seeds, so read them as a template.
Each stage is idempotent. A stage that finishes leaves a `.done` file and a binding beside it,
`<stage>.done.json`, written atomically: the SHA-256 of the stage's manifest, checkpoint and verify report,
the queue its read launched, both run ids and the arm's role. Run with the same environment, a stage
whose binding still holds is skipped, a short read resumes at the game, and a `.done` that does not bind
to the stage stops the script. Each script launches
as one job under `anvil.runs`, and they share the exit codes of `scripts/v2_lookahead_lib.sh`:

| Exit | Meaning | What `anvil.runs` records |
|---|---|---|
| 0 | done, a scientific stop included (an unconfirmed lift, a dose stopped at its shakedown) | `done` |
| 1 | a check or a stage failed, or the run needs reconciling by hand: an earlier writer is still alive, a GPU-yield void, or evidence missing from an arm | `failed` |
| 3 | stopped before the work was finished: a `STOP` file in the script's directory between stages, a `STOP` that reached a read, or a read left with an unfinished invocation | `paused` only when `anvil.runs pause` wrote the `STOP`; `failed` otherwise |
| 4 | a report did not read; the games are on disk | `failed` |

After exit 3 or 4 the same command resumes; `anvil.runs relaunch` also removes the `STOP` files that
`pause` wrote. A `STOP` written by hand stays until you remove it. After exit 1, read the script's
`queue.log` first.

The reads resume through `scripts/final_read.py --resume`, which needs `--skip-ante` and `--jar` and
refuses `--cells`. It binds the read's identity (its arguments, the content hashes of the checkpoint,
jar, pairs file and ability table, each seat's harness flags, the serving arguments and
`ANVIL_EXTRA_JVM_OPTS`, the port) to the queue it launched, in `data/runs/<name>-read.identity.json`,
written before the queue. A launch with the same identity resumes that queue and no other, and each run
of the queue must still be what the identity names: its flags, counts, bridge, format, pool, GPU yield
and its copy of the pairs file. No recovery runs while an earlier writer of the queue is alive: a python
or java process that names the queue or one of its runs, or a server on the runs' port, as a supervisor
that died alone leaves them. Stop them (`anvil.runs stop`), then launch again. A worker invocation that
started a game it did not finish is moved out of the run whole, to `<run>/quarantine/`, with the run's
merged `games.jsonl` and `summary.json`, and its games play again, so each game's frames, census,
labels and outcome come from one invocation. A run with a GPU-yield void is not recovered: the script
exits 1 for reconciling by hand. A fresh read moves the old server log and its segments aside, to
`data/runs/<name>-arm-server.stale-<stamp>/`; a resume keeps a segment only if it served a model.

The pilot needs matchups that none of its reads uses. `scripts/lookahead_pairs.py` draws them from the
pool's matchups that are not on the read schedule. It draws 500 matchups at seed 20270501 and 500
more, disjoint from them, at 20270502. It writes `data/pool/lookahead-pilot/` with each file's
SHA-256, and `--check` rebuilds the files and fails on any difference.

```bash
uv run python scripts/lookahead_pairs.py --check
uv run python -m anvil.runs launch --name la-gen --dir data/runs/lookahead-pilot/gen \
  --launched-by '<name>' --watch 'data/runs/lagen*' --stall-min 120 --resume-on-gone \
  -- env TRANCHE=gen bash scripts/v2_lookahead_gen.sh
# only if line 1 reads a near miss:
uv run python -m anvil.runs launch --name la-t2 --dir data/runs/lookahead-pilot/t2 \
  --launched-by '<name>' --watch 'data/runs/lat2*' --stall-min 120 --resume-on-gone \
  -- env TRANCHE=t2 bash scripts/v2_lookahead_gen.sh
```

`v2_lookahead_gen.sh` plays one tranche. It plays 5,000 games with lookahead and 5,000 without, on the
same seeds and matchups, with census and observations on, and labels on the searched arm only. The
fit reads the searched games from the workers' files, so nothing is ingested.

Before it plays, it checks the jar's hash, that the fork checkout is at the jar's commit (the
`.commit` file beside the jar) and clean, that the pairs files rebuild, and that the decks are installed
as the pool built them. It then writes a manifest of what the games depend on and checks it against the
recipe the arm file's seed manifest resolves for the stage, before any server starts. On `gen` and
`t2` every field must be the recipe's: the teacher by content at any path, the stage's own pairs file
and seed base, the counts, the merged ability table, the search flags, the serving flags, the JVM
options with the census cap, 24 workers, the GPU yield off, and the jar with its frozen commit. Only
`TRANCHE=smoke` may play elsewhere, against the frozen hashes alone. A relaunch whose manifest differs
is refused. `t2` runs only when the generation's arms are done and its lift reads a near miss.

The generation runs with the harness's GPU yield off (`final_read.py --no-yield-gpu`): a yield would void
games that are training data. After each arm, `lookahead_reads.py verify` checks every run manifest,
every worker's command (the jar and the JVM options), every server log segment (the checkpoint, greedy,
no pass delta, no carry, the ability table, the allocation head on the searched arm, one model line a
server of the fleet) and every search row (no answer stage, option identity with no scan mismatch). It
then reconciles the arm file by file, streamed: every game of the range is finished by exactly one
invocation whose outcome is the merged record's; each game that ran to its end has a complete
observation frame, a census opened and closed (or cut at its byte cap), and on the searched arm search
or allocation rows; each invocation's leak tally covers exactly its search rows; and no run has a
GPU-yield void. It writes `<stage>.verify.json`, and missing evidence refuses the arm's `.done`. The
tranche's `DONE` lists the digests of its manifest, both bindings and its reports.

The `reads` stage writes three things:
- the lift: searched minus plain, paired by game, with matchup-clustered errors and line 1's verdict;
- on `t2`, the second tranche's own lift with no line, and the lift pooled with `gen`, which decides;
- the allocation's weighted recall.

`RAWCAP` sets the census's byte cap a game (the worker property `anvil.census.rawcap`, passed through
`ANVIL_EXTRA_JVM_OPTS`). The script's default is 256 MiB; the fork's own is 16 MiB.

`scripts/lookahead_reads.py` holds the reads. Each subcommand writes JSON, with no NaN (a figure that
cannot be computed is null), and prints a table. Missing or non-finite evidence gives no verdict, and
the subcommand exits 4:

| Subcommand | What it reads |
|---|---|
| `paired --a <runs> --b <runs> --bases <b,...> --line lift\|dose\|doubled\|none` | a paired read by seed base and pooled, by game and clustered by matchup and by seed index, with the plan's line; the pairing requires each run's jar, schedule and counts and compares decks whole |
| `recall --runs <runs>` | the allocation's weighted recall on searched runs: only a window the head took counts, a floor window weighs 1/floor, an unserved one is counted apart, and a window with no margin counts as a negative; its report carries an identity (the runs, their seed bases and purposes) |
| `shakedown --dose <runs> --teacher <runs> --verdict <file>` | capped games, crashes and skips, the first-attempt veto rate and the first-ask pass rate beside the teacher's, each stop decided on exact counts |
| `doses --fit --teacher-ckpt --gen --t2` | the production fit's two doses, from its contract, selections, evaluations and checkpoints |
| `shakedown-check --shake --doses --teacher-ckpt` | each dose's outcome from the shakedown's completion: `go TAG CKPT`, `stopped TAG REASONS` or `dropped TAG REASON` |
| `decide --reads --shake --fit --teacher-ckpt --gen --t2 [--check]` | lines 2 to 5 and the final decision, recomputed from every stage's evidence into `lines.json` and `final.json`, withdrawn first (`--check` compares) |
| `double-mark --reads --shake --fit --teacher-ckpt --tag` | the one doubling's record, bound to the unclear lines it was chosen on, and checked again on every relaunch |
| `h2h --report <h2h.json> --dose --a --b` | line 5 on a head-to-head report, checked to be the frozen recipe's full read of that dose |
| `precon --reads --shake --fit --teacher-ckpt --gen --t2` | the precon pairing, on the decision as it recomputes |
| `verify`, `manifest`, `decks [--source-dir]`, `done-mark`, `done-check`, `done-digests`, `extension-mark`, `extension-check` | the checks and completion records the drivers use |

After the fit (`scripts/lookahead_fit_grid.py`, its `--out` at `data/runs/lookahead-pilot/fit`), the
reads run in two scripts:

```bash
uv run python scripts/lookahead_reads.py doses --fit data/runs/lookahead-pilot/fit \
  --teacher-ckpt data/training/big-run/iter-405/train/last.pt   # what they will read
bash scripts/v2_lookahead_shakedown.sh
bash scripts/v2_lookahead_reads.sh
DOUBLE=T05 STAGES="double precon" bash scripts/v2_lookahead_reads.sh
```

Both take their doses from the production fit and from nothing else. `lookahead_reads.py doses` first
requires line 1 confirmed: the generation's `DONE` naming exactly its stage's files by digest, both arms
through their completion records under the registered recipe, and the line as it recomputes from the
paired arms (on a near miss, the second tranche's likewise and the pooled line). Every arm any stage reads
is checked this way, its run manifests as they are now against its stage's manifest. It then requires the grid's `contract.json` to be the production grid's
(its version, both doses, the three learning rates, 4,000 steps saved every 500, the plan's rule), its
teacher to be the frozen one by content, its training runs to be the confirmed lift's searched runs,
its anchor stores to be the plan's (the scorer pilot's `iter-405` stores under `data/trajectories`), and its
ability table to be the frozen one by content.
Each dose is read from `selection-T0.05.json` and `selection-T0.025.json`, which must be the selections
the finished `manifest.json` published under the contract's digest. A served dose's chosen evaluation
must be the grid's own `eval-<step>.json` at the selection's step and rate, with the contract's digest,
its grid position and its G. Its checkpoint must be the fit's `step-<step>.pt`, whose SHA-256 the
evaluation and the fit's `done.json` both name. A selection that dropped its dose gives the dose
dropped, with the selection's reason. `FIT` points both scripts at another grid.

The shakedown plays 500 games for each dose the fit serves and for `iter-405`, on the read schedule at
seed base 20270510; when every dose is dropped it plays nothing. It writes `doses.json`, each dose's
report and verdict, `go`, `stopped` or `no-read` (the last exits 4), and a `DONE` with their digests. A
census-derived stop (the veto rate, the pass gap) counts only when every game read has one census,
opened with its seed and closed; capped games and crashes stop a dose whatever its census. When the
census is incomplete the report gives neither rate and names the statistics it does not read
(`stats_unread`), whose rules print NOT APPLICABLE at the close.

The reads script takes each dose's outcome from `shakedown-check`, which requires the shakedown's
`DONE` to hold, its doses to be the fit's, the teacher's arms and each played dose's arms done for their
checkpoints, and each report of those arms with its verdict file's verdict. It plays only the doses
that went on; when none did, it plays no reference and the decision reads `no-dose-read`. It checks the
schedule's decks before anything plays, then runs, in order:
1. each dose against the heuristic at seed bases 20270511 and 20270512, paired with one shared pair of
   `iter-405` arms, each arm taken through its completion record;
2. the lines: `decide` recomputes them and the decision from the evidence of every stage before, into
   `lines.json` and `final.json`; a pass whose head to head is due waits for it before the precon read;
3. the head to head at 20270513, when the better dose reads +0.3pp or more, as line 5: 5,000 games a
   seating, five games a pair, on the read schedule, whatever the environment says.
   `h2h_read.py --resume --pause-exit 3` binds the read to its queue by identity
   (`data/runs/<name>-h2h.identity.json`), refuses another identity under the same name, quarantines an
   unfinished invocation, resumes at the game, and exits 3 on a stop with games to play. Each segment's
   finished games are recorded at its start and at its end, however it ended. Line 5 requires both arms
   complete, the frozen recipe, the identity record unchanged since the report, its queue's arms, every
   segment's counts with every fleet child's, both seats' routing in a segment that routed asks and a
   recorded idle end in one that routed none, read from the counts files as they are, and figures that recompute
   from the games; the decision keeps the report's digest;
4. the precon read at 20270516, two games a matchup over the 500 precon matchups, when the decision
   reads a pass. The precon decks must be installed as their copies in `data/runs/m13-precon/decks`. An
   extended card table is reused only under its extension record (`extension.json`: the source
   checkpoint, the extended checkpoint, and the pool manifest and embedding table it names, by content),
   and the precon pairing names each side's extension.

`DOUBLE=<tag>` adds seed bases 20270514 and 20270515 for line 4's one doubling. `double-mark` records it
(`doubled.json`) only when the lines read unclear and the tag is their better dose, bound to the lines'
digest, and checks the record again on every relaunch before a game is played; a second doubling is
refused, and doubling games with no record are refused, never read as no doubling. The decision is
withdrawn while the doubling plays, and `decide` then reads it from all four bases. Every stage that
changes evidence removes the decision first, and a decision that does not recompute is removed, never
left standing.

At the close, `scripts/arm_close_report.py --arm v2-lookahead-pilot --strict` reads which reads the
evidence calls for from the stages' own completions (`lookahead_reads.pilot_applicability`), for this arm
by its name. It holds the close, and publishes no record and no packet, on reads other than the
registered set, a paired read off its registered bases or naming no completion records, any read that is
neither on file nor omitted with a reason, a read the evidence calls for that is omitted or one it does
not that is on file, a paired read whose sides are not the evidence's (a reversed lift), whose roles or
checkpoints differ, or whose arms' completion records (`verified:`) no longer bind their manifests and
verify reports, a report that is not the very file the decision verified (its sha256), a report with no
identity or one its `expect` does not pin, and statistics left unread other than a shakedown's census
rates after a verified outcome stop.

### 8c. Optional: a second round of the distillation

A second round distils lookahead on the first round's served network ([plan](v2-lookahead-round2.md); its
rules are in `docs/data/arms/v2-lookahead-round2.yaml`). The scripts of §8b run it unchanged, because a
round is its arm file's to say. The environment variable `LOOKAHEAD_ARM` names the arm whose `seeds:`
block the drivers and `scripts/lookahead_reads.py` read: the round's directory, the reads' name prefixes,
the teacher and its tag, the fit's doses and rates, and every seed base
([docs/data/README.md](../data/README.md) lists the keys). Unset, it is the pilot, and every command of
§8b means what it meant. One round's command refuses the other's evidence, by the teacher's content, the
seed bases, the fit's grid and the reads' names.

The round's teacher is written once, before the launch, in three steps. The fit writes a checkpoint
without an allocation fit (`alloc_fit`), and a server serves the allocation head only with one, so the
first round's file cannot play the searched arm. The head is the first teacher's, which the fit freezes,
on a trunk the fit moved, so its threshold is refitted and not copied: at `iter-405`'s tau 0.01855 the new
teacher reads a weighted recall of 0.8465 ± 0.0098 on 0.339 of windows, against `iter-405`'s 0.9092 ±
0.0097 on 0.431. M13's loop refitted the threshold to a recall of 0.9 at every iteration, and the round
does the same once: at tau 0.0128 the new teacher reads 0.9011 ± 0.0097 on 0.421 of windows. The arm file
fixes 0.0128 (`seeds.teacher.alloc_tau`, and `-searchalloc` in `seeds.search_flags`).

First, the evidence. `alloc-precheck` scores the searched windows of the first round's generation under
both checkpoints, as the fit builds and serves them. It reports each network's weighted recall by the
recall read's own positives and weights, the share of windows each would search, how often the two decide
alike, the threshold at the recall pin, and each network at every threshold of `--taus`:

```sh
uv run python scripts/lookahead_reads.py alloc-precheck \
  --runs "$(cat data/runs/lookahead-pilot/gen/search.done)" --served 405 --tau 0.01855 --taus 0.01855,0.0128 \
  --ckpt 405=data/training/big-run/iter-405/train/last.pt \
  --ckpt T05=data/runs/lookahead-pilot/fit/fit-T0.05-lr1e-05/step-2000.pt \
  --abilities data/embeddings/abil-cf2ca6ba-m13-qwen3 \
  --scores data/training/la-round2-teacher/alloc-precheck.scores.jsonl \
  --out data/training/la-round2-teacher/alloc-precheck.json
```

It needs the GPU for about four minutes and reads the runs one game at a time. The scores file (about 24
MB) is kept beside the report: the report names it and each checkpoint by sha256, so the figures recompute
from it without the GPU, and a second call reads it in place of scoring, after checking that its first
line names these checkpoints and runs. The positives are the first teacher's searches on the first
teacher's games, so the figures are a forecast of the round's own recall read and not that read.

Second, the copy:

```sh
uv run python scripts/lookahead_reads.py restore-alloc \
  --fitted data/runs/lookahead-pilot/fit/fit-T0.05-lr1e-05/step-2000.pt \
  --alloc-from data/training/big-run/iter-405/train/last.pt \
  --tau 0.0128 --evidence data/training/la-round2-teacher/alloc-precheck.json \
  --out data/training/la-round2-teacher/last.pt
```

It runs on the CPU. The record it writes carries the threshold given, the definitions of the first
teacher's record (the acting bar, the floor and its weight, the recall pin), that record's tau as
`prev_tau`, and under `provenance` both files' sha256, the evidence's sha256 and its figures at both
thresholds, the rows and positives, and the statement that the positives are the other network's. It
refuses an `--out` that exists, two files whose allocation heads are not the same tensors, an evidence
file that is not of these two checkpoints by sha256, and a threshold the evidence does not report. It
writes the copy beside `--out`, reads it back, compares every tensor with the fitted file's by name, dtype,
shape and bytes, and only then links it into place. It prints the copy's sha256 and the digest of the state
dict, which is the same for the fitted file and the copy.

Third, the fill and the proof. The printed sha256 replaces the 64 zeros at `seeds.teacher.sha256` in
`docs/data/arms/v2-lookahead-round2.yaml`; until then every command of the round refuses to read it. Then:

```sh
uv run python scripts/docs_build.py
LOOKAHEAD_ARM=v2-lookahead-round2 uv run python scripts/lookahead_reads.py first-step-check
LOOKAHEAD_ARM=v2-lookahead-round2 uv run python scripts/lookahead_reads.py alloc-check
```

`first-step-check` passes when the teacher's file is the one the arm file freezes, holds the weights the
first round's strength arms served (one digest for the two state dicts) under the same config apart from
the allocation fit, and those arms stand for the pooled read. `alloc-check`, with no arguments, passes
when the frozen teacher's record carries the tau the round's search flags name. The chain makes the first
check again before anything plays, the generation's driver makes the second before its searched arm
plays, and `verify` holds the searched arm's checkpoint to the flags' tau once more after the play.

One chain runs the round:

```sh
uv run python -m anvil.runs launch --name la-round2 --dir data/runs/lookahead-round2 --quiet-box \
  --launched-by '<name> [<ref>]' --watch 'data/runs/l2*' --stall-min 120 --resume-on-gone \
  -- bash scripts/v2_lookahead_round2.sh
```

`scripts/v2_lookahead_round2.sh` plays the generation, reads line 1, runs the fit, reads line 2, plays the
shakedown, reads line 3, and plays the strength read with lines 4 to 6
(`scripts/v2_lookahead_round2_reads.sh`). A stage whose evidence already stands and reads is skipped, so
the same command resumes after a kill, a pause or a failure. A relaunch of a finished round plays and
fits nothing; it reads the lines again from the same evidence. Before anything plays, the chain checks the
teacher and the reference by content, the schedule's decks, the first round's strength arms that the
pooled read takes, and that the teacher's file holds the weights the first round's arms served
(`lookahead_reads.py first-step-check` compares the two state dicts' digests and the two configs). The
generation's driver, which the chain runs first, checks before its searched arm plays that the teacher's
checkpoint carries the allocation fit the search flags name (`lookahead_reads.py alloc-check`). The
drivers take the worker count, the server count and the port from the arm file and their own defaults:
`WORKERS`, `SERVERS` and `PORT` in the chain's environment reach none of them.

Each round writes in its own directory and under its own run names. A command of
`scripts/lookahead_reads.py` and every driver refuses a destination (`--out`, `--reads`, `OUT_DIR`,
`CHAIN_DIR`) inside another registered round's directory and a run name under another round's prefix,
before it writes or withdraws anything, and exits 2 from a driver. A smoke of the round's generation
(`TRANCHE=smoke` with `LOOKAHEAD_ARM=v2-lookahead-round2`) names its reads `l2smoke`, not the pilot's
`lasmoke`.

| Exit | Meaning |
|---|---|
| 0 | The round is done. Either lines 4 to 6 are read (`data/runs/lookahead-round2/reads/lines.json`), or the round ended at line 1, 2 or 3, which is a result. `data/runs/lookahead-round2/OUTCOME` holds one sentence that says which. |
| 1 | A check or a stage failed, or a run needs reconciling by hand. |
| 2 | A usage error: a driver refused its launch (a destination or a run name of another round, a stage the round does not have). |
| 3 | The round stopped at a `STOP`. No `OUTCOME` is written, and the same command resumes. The chain looks for a `STOP` once more before it writes `OUTCOME`, so a pause that arrives during the last read leaves the round paused. |
| 4 | A report did not read, and the same command reads it again. When `lines.json` is written, the lines stand and only a read beside them is missing: `not_read` in the file names it (a read against `iter-405`, the pooled read, or the first round's G). |

The codes are those of §8b's drivers. `anvil.runs` records a round that ended at a line as `done`, so
`OUTCOME` is the first file to read after it. `anvil.runs pause --name la-round2` writes `STOP` in the
round's directory and in the watched runs. The drivers stop at it between reads, a live read drains at the
game, and the chain passes it on to the fit, which reads `STOP` in its own directory.

The allocation's recall has no line and stops nothing. When the generation's reads finish, the chain's log
prints it at the round's tau beside the first round's 0.908 at tau 0.01855. Beside each recall it prints
the share of the candidate windows that was searched (the head's share apart) and the weighted positive
rate, the positive weight over the candidate windows. The first round's read 0.492 searched (the head
0.434) and 0.0380 weighted positives a window. If line 1 stops the round, a positive rate that fell says
lookahead has less to find on the new teacher, and a searched share or a recall that fell says the
allocation no longer finds it. The log also prints the first round's lift with its error beside line 1,
whichever way line 1 reads.

The strength read plays `iter-405`, the teacher and the fit's served checkpoint on the two strength bases.
`lookahead_reads.py round2-lines` recomputes the decision from every stage's evidence and judges the new
network minus the teacher on its by-game t: 2 or more adds, under 1 does not add, and between them is
unclear. It prints three reads beside the line that decide nothing: the new network minus `iter-405`, the
teacher minus `iter-405` on the new bases, and that read pooled with the first round's own arms, which it
reads through their completion records and never writes. The first round's arms are bound by the sha256 of
the file they served and the round's arms by the teacher's, and `lines.json` records the binding with the
state dicts' common digest (`paired.first_step_pooled.binding`). The line needs only its own two arms: a
read beside it that does not read is named in `not_read` and the line is still written, with exit 4. The round closes with the ordinary
`scripts/arm_close_report.py --arm v2-lookahead-round2`, after its reads' run directories are filled in
from `lines.json`.

## 9. What it costs

| Stage | Wall (one 7950X + 4090) |
|---|---|
| 4,000 heuristic games at 16 workers | ~1 h |
| BC, 200K steps at batch 32 | ~2 h |
| 25 self-play iterations × 480 games | ~10–12 h |
| One 2,000-game paired read | ~1.5 h |
| 7a: the same loop under the search | ~2.5× the plain loop per game (24 workers × 2 servers) |

## Troubleshooting

- **`no forge jar under $FORGE_DIR/forge-gui-desktop/target`**: build the fork (step 1) or export
  `FORGE_DIR` (the harness has no fallback when it is unset).
- **Workers exit 1 with empty logs**: `DISPLAY` points at a display that is not there. Unset it
  (the harness then runs the workers headless), or start one: `Xvfb :0 &`.
- **`N pool cards have no cardsfolder script (pool/fork mismatch?)`**: a deck names a card the
  fork does not script, or `FORGE_DIR` points at a different Forge. Fix the decklist or the path.
- **`installed pool decks differ from data/pool/decks`**: re-run `install`; something edited the
  Forge deck store.
- **`VocabError: unknown format '<GameType>'`**: the model has no format row for `$GAME`
  (Commander and Constructed have theirs). See [format onboarding](format-onboarding.md#adding-a-format).
- **`FileNotFoundError` on `raw/decks/<id>.json`**: every decklist needs a `<id>.json` beside it;
  `{}` is enough.
- **The build included fewer decks than you gave it**: read its excluded list; the usual causes
  are the slot's banlist (step 3), an unresolved card name, or the deck shape.
- **Learner OOM**: lower `--batch` (BC) or `--rl-seg` (self-play).
- **The loop halts after its first iteration with a `gate:` line**: the model was served or
  recorded wrongly, so no later iteration would be sound. The line names the largest tags; the
  server's tracebacks for the first three errors per tag are in the iteration's `server.log`.
  Fix the cause and clear the rejected iteration before relaunching. Raise `--gate-fallbacks`
  or pass `--first-iter-gate off` only for a level you have already explained.
- **The veto guard halts the loop**: read `monitor.jsonl`; a veto rate climbing past 4× iteration
  0 usually means the penalty is too small for your pool. Restart from the last good iteration
  with `--penalty 0.02`.

## Where the numbers come from

Throughput and corpus sizes: [ADR-0003](../decisions/ADR-0003-m0-closeout.md),
[ADR-0009](../decisions/ADR-0009-m1-closeout.md). The loop recipe: [d6-vtrace-loop.md](d6-vtrace-loop.md),
[ADR-0026](../decisions/ADR-0026-m3-closeout.md). The external replication: [devlog 2026-09-07](../devlog/2026-09-07-session2.md).
The search (7a): design doc [§3e](anvil-design-v2.md#3e-search-as-the-behavior-policy-m12-adr-0101--adr-0118).
The rules behind "read with 2,000 paired games, never per-round evals": [standing-rules.md](../standing-rules.md).
