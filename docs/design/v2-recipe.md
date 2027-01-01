# The recipe: from an empty network to a trained one

**Doc status:** living · the one home of v2's recipe, its stages and every setting. The first run ([packet](../generated/arms/v2-main-1.md)) followed it on the live pool; the second run ([v2-second-run.md](v2-second-run.md)) follows it on the precon pool. A setting changes here and in the script it names, together.

The recipe takes a pool of decks and gives a network that plays them. It first copies Forge's own AI (the heuristic) from recorded games, then improves on it by playing. No human game and no language model's judgement is in it. On one desktop with one graphics card the first run took about 41 hours of box time, with 10 more for its reads.

## The stages

| Stage | What it does | What it learns from | Script | First run |
|---|---|---|---|---|
| 1. Label games | The heuristic plays itself and every choice is recorded | | `v2_label_games.sh` | 17.4 h |
| 2. Text tables | Every card name and ability of those games gets a row, made from its printed text by a fixed text model | | `extend_v2_tables.py` | under 1 h |
| 3. The rung | An empty network learns to answer as the heuristic did | The recorded answers, and who won for the value | `v2_rung_fit.sh`, `v2_fit_read.py` | 8.5 h |
| 4. The value's branch | Two layers of the value's own are fitted on the rung's frozen trunk | Who won each recorded game | `v2_value_branch.sh` | about 2 h |
| 5. The block | The network plays, learns from the results, and plays again | Who won its own games | `v2_loop.py` | 11.6 h |
| 6. The average | The weights of the last five accepted states are averaged | | `anvil.v2.average` | minutes |

The reads stand between the stages. `v2_rung_play.sh` plays them and `v2_arm_close.py` scores them.

**Every script takes the pool as `POOL`** (`v2_loop.py` as `--pool`): `dc` is the live pool and the default, and `precon` is the 160 training decks of the precon pool. `scripts/v2_pool.sh` holds what a pool means, and `data/pool/CURRENT` does not move.

## The network

One transformer trunk of 10 layers, width 512 and 8 heads reads the position as a list of tokens, and every kind of choice is answered from it ([v2-network.md](v2-network.md)). A card and an ability enter as the embedding of their text (2,560 numbers) with a learned row of 48 beside it. The value has two layers of its own. The rung's fit trains them in passing and cut from the trunk, and stage 4 replaces them with layers fitted afresh. The heads and their form are in the [contracts](v2-contracts.md).

## The settings

### 1. Label games

- 46,080 games to train and 4,608 held out, one game a matchup, both seats the heuristic, all decks of the pool that train.
- Seed bases of their own: 20271001 held and 20272001 train on the live pool. Another pool gets others (`HELD_SEED`, `TRAIN_SEED`).
- 16 workers of 2 GB. The run waits while another program uses the graphics card or under 10 GB of memory are free.

### 2. Text tables

The pool's card table needs its texts beside it (`anvil.encoder texts --format precon`), and `collect` refuses one without. `collect` finds every name and key outside the pool's base tables and gives it its text, `embed` makes the rows, and `check` sweeps all games again. The bar: nothing the games hold is outside the tables.

### 3. The rung

- 96,000 steps of 256 choices, in 24 states of 4,000 steps. The last state is the rung, and no state is chosen by its read.
- Rate 1e-4, reached over 1,000 steps, and falling to zero over the last 16,000.
- 15% of priority choices and 30% of payment choices are used, and all of the rest (`--shares priority=0.15,pay=0.3`).
- A set is scored in any order (`--any-order`), and the gradient's length is held to 1 for the policy and the value apart (`--clip-apart`).
- **The bar for a task** is read on all 4,608 held-out games by `v2_fit_read.py` ([v2-first-rung.md](v2-first-rung.md), section 4). A task that fails it is left to the heuristic in stage 5. The live pool's rung passed 28 of 34.

### 4. The value's branch

- 16 choices of each seat of the training games, in eight pairs of neighbours; 5,600 steps of 512 pairs at a rate of 3e-4 that falls to zero. The state with the lowest cross-entropy on 1,024 held-out games is kept.
- A pull of 0.3 holds the values of neighbouring choices together. It belongs to this fit and to no other stage.
- **The rule:** on 1,536 other held-out games the branch must beat the plain head `both` by 0.005 of cross-entropy, with the 95% interval below zero. The script writes no network where it does not.

### 5. The block

- 9,600 games in 20 batches of 480: a quarter against the heuristic from each seat and half against itself. Every answer is drawn from the network's own odds, never the most likely one.
- After each batch the network learns from those games once and they are dropped. The rate is 1e-5 for the policy and for the value, reached over 10 steps, in batches of 16 stretches of up to 256 choices.
- Credit runs back over a game with a trace of 0.97. No pull, no entropy bonus and no price on a refused play.
- **Its guards.** A batch whose policy moved by more than 0.06 (KL) is refused, and so is one whose entropy is under half or over twice the first three batches'. Two refused in a row, or a score against the heuristic four errors under the earlier batches', end the run. The share of undone answers is reported and refuses nothing.
- 512 held-out label games are read after each batch, to see a rare task slip.

The flags: `--batch-games 480 --watch-games 512 -- --lr 1e-5 --value-lr 1e-5 --batch 16 --warmup 10 --chunk 256 --clip-apart true --grad-rows-every 20 --workers 12`. The trainer's own defaults hold for the rest and are written in every state's `state.json`.

### 6. The average

The mean of the weights of the last five accepted states. It is the block's network, whatever the reads say of the last state.

## The reads

The network takes its most likely answer in every read, and the heuristic is the opponent.

| Read | Games | What it decides |
|---|---|---|
| The rung on training decks | 5,000 on seeds no training game used | Under 0.40 the block does not start |
| The average, paired with the rung | the same 5,000 | Whether the block gained, at t of 2 |
| The last state, paired with the average | the same 5,000 | Whether the block was stable |
| Held-out decks, where the pool has them | 5,000 a player ([precon-benchmark.md](precon-benchmark.md)) | Whether the gain carries to unseen decks |

## What the first run did otherwise

The first run found these settings as it went, so it was not one pass of the recipe.

- **The value's branch was chosen in two fits.** Four plain heads were compared first (section 3c of [v2-first-rung.md](v2-first-rung.md)), and the branch was read against the best of them. The recipe fits the branch once and reads it against the `both` learned beside it, which is the weaker reference by 0.007 ± 0.002. The branch passed by 0.049.
- **Its rung carried a plain value head,** since the layers entered the network after that fit. No choice depends on it, and stage 4 replaced it in both runs.
- **Its rung was read with every task served,** while its block left six rare tasks to the heuristic. The recipe serves both by the rung's bar (`SERVE="--approved <read>"`), so the two sides differ in the weights alone.
- **The guard on undone answers refused two of its batches.** It refuses none now (the user, 12-29).
- **Smaller fits came first,** of 11,520 games, to find the rate's fall and the shares.
