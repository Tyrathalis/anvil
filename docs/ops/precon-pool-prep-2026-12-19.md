# The precon pool's preparation, 2026-12-19 (`O-147`)

**Doc status:** record · the findings of the session that built the precon pool beside the live one, on the fork pin `525a86a59f`. The card listing by deck is [precon-pool-card-check-2026-12-19.md](precon-pool-card-check-2026-12-19.md).

**The precon pool is built as `869c95f1`, beside the live pool and without moving its pin.** It holds 178 decks and 6,586 cards. Every card has a script at the pin, so no deck is excluded and none needs a substitution. Its card embeddings are made. The ability table, the heuristic's games for the pool's own first rung and the repeat-launch null are not done, and each waits on work named in the last section. One choice is the user's: which decks, if any, are held out of training.

## The deck list

**The pool's source is the benchmark's folder, `data/benchmark/precons-178/decks/`, which is the list of 178.** The two counts on file are the same list at two dates.

- **184 is Forge's own count.** [ADR-0126](../decisions/ADR-0126-m12-closeout.md) counted the 184 files of `res/quest/commanderprecons` on 11-16, with 6,543 unique cards.
- **178 is the benchmark's list** ([ADR-0130](../decisions/ADR-0130-m13-held-out-precon-read.md), addendum of 11-19, the user). It is the 184 files, less the eight Commander Anthology reprints of set codes CMA and CM2, plus two Secret Lair decks Forge does not package, which sit in `scripts/precon_extra/`. [ADR-0140](../decisions/ADR-0140-precon-benchmark-pins.md) and [ADR-0146](../decisions/ADR-0146-the-goal-is-the-recipe.md) name this list.
- **The pin's files give the same 178.** At `525a86a59f` the fork's folder holds 184 files, eight of them CMA or CM2, and the 176 that remain with the two extra lists are the 178 names of the benchmark's `deck-map.json`. Card for card and count for count, each of the 178 is the same deck in both places.
- **42 of the 178 files differ in bytes from the pin's copies, and only in the header.** Upstream added a `Set=` line to 38 files and a `Date=` line to 12 since the benchmark was copied on 11-19. No card line differs.

The benchmark's copies are the source for two reasons. They are installed, byte for byte, at `~/.forge/decks/commander/anvil-precons-178/`, so a training game names a deck `anvil-precons-178/pc-NNN.dck` as every precon read on file does. And taking the pin's copies instead would change 42 installed files that those reads' records point at, for no change in any card.

## The cards against the pin

The check resolves every card name of the 178 decks against the card scripts of `../forge/forge-gui/res/cardsfolder` at `525a86a59f`, and reads each script's `AI:` lines. It is part of the pool's build and writes `data/pool/precon/card-check-869c95f1.json`.

| Count | Value |
|---|---|
| Decks | 178, each of 100 cards; 172 with one commander and 6 with two |
| Unique cards | 6,586: 6,580 that are not basic lands and the six basic land names |
| Outside `cf2ca6ba` | 5,993; the other 593 are in the live pool |
| With no script at the pin | 0 |
| Decks excluded | 0 |
| `AI:RemoveDeck:All` | 319 cards in 165 decks |
| `AI:RemoveDeck:Random` | 368 cards in 175 decks |
| `AI:RemoveDeck:NonCommander` | 29 cards, at least one in every deck |

- **The count of 6,583 on file is by spelling, and 6,580 is by card.** Nine deck-file spellings resolve to another name. Three of them fold into a card another deck spells differently (AEther Gale, AEther Snap and AEthermage's Touch). Six are renames with no fold, two of them Universes Within names: Arvinox, the Mind Flail is Mind Flayer, the Shadow, and Baldin, Century Herdmaster is E. Honda, Sumo Champion. A split card is pooled by its first face, as the live pool does and as v2's encoder looks it up.
- **By ADR-0140's tiers** the cards that are not basic lands number 2,156 in the 46 decks of tier 1, 4,571 in the 113 of tier 2 and 6,580 in the 178 of tier 3.
- **No deck is unplayable whole.** Forge calls a card unsupported only when a deck names a card with no script, and there is none.
- **The `RemoveDeck` hints say the stock AI plays a card badly, and the engine runs the card either way.** `All` keeps a card out of every deck Forge builds for its AI, `Random` out of the decks it builds at random, and `NonCommander` out of AI decks that are not Commander decks. 692 cards carry at least one of the three, and 24 carry both `All` and `Random`. Nothing has to be done for the pool. The hints matter to the first rung, which imitates the heuristic, and to the heuristic as a reference opponent: on these cards the teacher is weak.
- **Eight decks have a commander marked `All`:** Counterpunch (Ghave, Guru of Spores), Political Puppets (Zedruu the Greathearted), Nature of the Beast (Marath, Will of the Wild), Built from Scratch (Daretti, Scrap Savant), Forged in Stone (Nahiri, the Lithomancer), Sworn to Darkness (Ob Nixilis of the Black Oath), Death Toll (Winter, Cynical Opportunist) and Wretched Ranks (Ghoulcaller Gisa). Five more have a commander marked `Random`: Faceless Menace, Dungeons of Death, Painbow, Deadly Disguise and Everyone's Invited!. The deck-strength analysis on file (`data/benchmark/precons-178/analysis.md`) has Political Puppets, Nature of the Beast and Built from Scratch as the worst decks of 2011, 2013 and 2014. That is three decks and no test of the link.

**The engine agrees on a smoke of 356 games.** The run `precon-pool-smoke` scheduled 178 pairs over the pool's manifest, two games a pair, both seats the plain heuristic, on the pin's jar `forge-b1-chk-i.jar` with seed base 20261219. All 356 games ended, 354 won and 2 drawn, with no void, no cap and no skipped game, and every deck played four games (`data/runs/precon-pool-smoke-20261219-072613`). It took 6 minutes on 8 workers. The smoke shows that each deck loads and that a game with it ends. It is not a null and not a rung's corpus, and four games a deck do not play every card.

**One game's log holds a known fault of the stock AI, now with a seed (`O-027`).** In game 317, Counter Intelligence against Counter Blitz on seed 4611732033898324994, `ComputerUtilCost.checkRemoveCounterCost` threw a `NullPointerException` three times. It reads the counter type of a remove-counter cost that is not paid from its source, and the type is null when the cost takes a counter of any kind. `AiController` catches the throw, and the heuristic plays nothing at that priority. The game ended as won. The code is upstream's, and the [upstream worklist](../design/upstream-worklist.md) holds the fault as seen once in 25,000 games with no reproduction named.

## The pool on disk

`data/pool/CURRENT` reads `cf2ca6ba` before and after, with the same hash (`4a61a36dc9f5…`) and the same modification time (2026-08-03 22:19:03). Every other file at the top of `data/pool/` has the hash it had before the build.

| File | What it is |
|---|---|
| `data/pool/precon/pool-869c95f1.json` | the manifest: 178 decks, 6,586 cards, the fork commit, each deck's file hash |
| `data/pool/precon/CURRENT` | the precon slot's own pin, `869c95f1` |
| `data/pool/precon/decks/anvil-precons-178/pc-NNN.dck` | the 178 deck files, byte copies of the benchmark's |
| `data/pool/precon/card-check-869c95f1.json` | the card check |
| `data/pool/precon/report-869c95f1.md` | the build's report |
| `data/pool/cache/forge-names-v2-525a86a59f8c.json`, `forge-aihints-v1-525a86a59f8c.json` | the name and hint scans of the pin's card scripts |
| `data/embeddings/869c95f1-qwen3.safetensors`, `.json` | the card embeddings |

- **The tooling had no way to build this pool.** `anvil.pool` read mtgtop8 exports, applied the Duel Commander ban list and wrote `data/pool/CURRENT` on every build. The precon pool is a third slot, `--format precon`, which reads Forge deck files from `--source`, applies no ban list, writes under `data/pool/precon/` and names every output by the pool version. Its build refuses a folder that holds another format's pin. The [quickstart](../design/quickstart-custom-pool.md), section 3a, has the commands, and `tests/test_pool_precon.py` holds the rule that a build leaves the live pin alone.
- **The installed decks verify clean against the pool.** The harness's check of the deck store passes on all 178 files with no install run, since the benchmark's decks were already there. `--pool --pool-format precon --format Commander` schedules games over the pool, and the smoke was launched that way.
- **A rebuild gives the same version.** A second build on the same folder and fork commit wrote the same manifest and card check, byte for byte.
- **The version is tied to the fork commit it was built on.** The manifest holds the commit, as the live pool's does, so the same decks built at a later pin hash to another version. The live pool kept `cf2ca6ba` across every pin since July, and the precon pool can be kept the same way unless a card's script is renamed.

## The embeddings

**The card table is `data/embeddings/869c95f1-qwen3`, 6,586 rows of 2,560 numbers in half precision, and it took 54 seconds of box time.** It was made the way the live pool's was, with `anvil.encoder embed --model qwen3 --format precon`, from the card text the pin's scripts give.

- **Cost.** The run `precon-pool-embed` took 55 seconds from launch to exit on the RTX 4090: 36 seconds to encode 206 batches of 32 and the rest to load the model. The model was read from the local cache with the hub offline, at revision `5cf2132abc99`, which is the revision of both earlier tables.
- **The rows agree with the earlier tables.** Of the 6,525 names the table shares with the extended table of 11-19 (`precon-620a4be5-qwen3`), the median cosine is 1.000000 and 32 rows are under 0.999, the lowest 0.9854 (Fateful Absence). Of the 593 it shares with `cf2ca6ba-qwen3` the median is 0.999997 and 11 are under 0.999. The low rows were not read one by one; a script whose text changed between fork commits is the expected cause.
- **v2 builds on it.** `Tables.load` and `V2Net.from_tables` read the table beside `abil-precon-m14-qwen3`, and the network has 43,520,226 parameters against 43,285,746 on the live pool's table. The difference is the 4,885 more card rows of 48 numbers each.

## What is not done, and what each part waits on

- **The ability table on the fork's final keys waits on the fork's key cleaning (`O-105`).** `abil-precon-m14-qwen3` is on the present keys, and a key that holds a card's engine id cannot be tabled.
- **The heuristic's games for the pool's own first rung wait on v2's controller at interface version 5 (`O-096`) and on the held-out decks (`O-070`).** The holdout is fixed before a rung game is generated.
- **The repeat-launch null on the grown pool waits on v2's controller (`O-130`).** The smoke here was launched once, so it says nothing about one seed playing one game.
- **A draw of training pairs that leaves decks out is not built.** `--pool` schedules over every deck of the manifest. If decks are held out, the schedule takes a list of them, and that is built when the choice below is made.
- **The pool is not registered in the state of record.** It is not the pool of any run yet, and `docs/data/state.yaml` is unchanged.

## The choice that is the user's: the decks held out of training (`O-070`)

ADR-0146 says both that the first precon run is on all 178 decks and that `O-070`'s document names the decks held out of training. The two meet only if "all 178" is the card pool and the benchmark, and the training games draw from fewer decks. That reading is the user's to confirm, with the size of the holdout.

What the pool says about it, on the 6,580 cards that are not basic lands:

- **4,518 cards, 68.7%, are in exactly one deck.** The median deck holds 29.6% of its cards alone, and the median by era is 25.8%, 29.6% and 30.7%.
- **A held-out deck is therefore about one third unseen cards,** against a median of 79.8% for a precon beside today's pool. Over 200 seeded draws of 18 decks, six an era, a mean of 460 cards (7.0%) are in no training deck and a held-out deck's unseen share averages 32.3%. A draw of 12 decks leaves 303 cards unseen and a draw of 30 leaves 779.

The options:

1. **Hold out no deck.** The model trains on every deck it is read on. The guard against fitting the decks is then only fresh seeds, until a new precon release arrives through an engine merge.
2. **Hold out a fixed sample drawn across the three eras,** by a recorded seed, before any rung game. The pool and the card table stay as built, since a held-out deck's cards still need their text rows; the cards a held-out deck holds alone have a text row and an untrained id row. A tier's figure is then reported on the trained decks and on the held-out decks apart.
3. **Hold out the newest decks,** the 25 of 2026 for one. It asks the question a deployed bot meets, a release it has not seen. It also takes the strongest year out of training, and it leaves tier 3 with no trained deck of its newest year.

**The recommendation is option 2 with 18 decks, six an era.** It keeps the guard ADR-0146 asks for at a tenth of the decks and 7% of the cards. It does not change the pool built here. The unseen share of about a third is lower than today's guard reads on, so the held-out figure will sit nearer the trained one than today's precon read sits to the plain read, and that is to be said when the bar is set. Option 3 is the better question and a worse first run: it can be asked later, for nothing, at the first engine merge that brings a new precon release.

## 12-19, later: the user holds decks out, and the draw is made

**The user ruled 12-19 that some decks are held out of training.** The user first asked whether a held-out deck's cards still reach the model, and the answer is in the next paragraph. The user named no count and no rule. The 18 decks, six an era, and the rule of the draw are this session's recommendation above, carried out; the file is refused a rewrite, so a different count is a deliberate redraw before any rung game is generated.

**A held-out deck's cards keep their text rows, and a card in no training deck has an untrained identity row.** v2 builds a card from its frozen text row and a learned row of 48 numbers ([v2-network.md](../design/v2-network.md)). The text row is made from the card's text for every card of the pool. The learned row moves only when a game holds the card, so for a card in no training deck it stays at its random start. The network file drops no identity row in training; whether it should is a question for the network and not for the pool.

**The draw is a rule with no seed to choose.** Within an era the decks are ranked by `sha256("<pool version>:<deck id>")` and the six lowest are held out. The rule was written before its result was read, and the 200 seeded draws above were not consulted for it. It is `anvil/pool/precon/holdout.py`, and the file is `data/pool/precon/holdout-869c95f1.json` (sha256 `675f8724509c…`), beside the manifest, which is unchanged.

| Era | Held-out decks |
|---|---|
| 2011 to 2020 | Evasive Maneuvers (2013), Built from Scratch (2014), Arcane Wizardry (2017), Arm for Battle (2020), Ruthless Regiment (2020), Symbiotic Swarm (2020) |
| 2021 to 2023 | Dungeons of Death (2021), Cabaretti Cacophony (2022), Mishra's Burnished Banner (2022), Tyranid Swarm (2022), Ahoy Mateys (2023), Paradox Power (2023) |
| 2024 to 2026 | Squirreled Away (2024), Tricky Terrain (2024), Living Energy (2025), Scions & Spellcraft (2025), Landing Party (2026), We Are the Borg (2026) |

- **160 decks train and 18 are held out.** 486 of the pool's 6,586 cards, 7.4%, are in no training deck. A held-out deck's share of such cards is 31.5% on average and runs from 14.9% to 54.3%.
- **The draw took what the rule gave.** It holds one deck whose commander is marked `AI:RemoveDeck:All` (Built from Scratch), one whose commander is marked `Random` (Dungeons of Death) and one deck of two commanders (Paradox Power). No deck was swapped.
- **The schedule that leaves them out is built.** The harness takes `--pool-decks all|train|heldout` with `--pool`. `all` is the default and reads no file: it gives the smoke's 178 pairs byte for byte. `train` leaves the held-out decks out, and `heldout` pairs them with each other. The run's manifest carries the side and the holdout file's sha256.
- **The engine's word, `precon-pool-train-smoke`.** 32 heuristic games on the training side, two a pair on 16 pairs, on the pin's jar: every game ended as won, no pair held a held-out deck, in 75 seconds on 4 workers.

**Still `O-070`'s to write:** the benchmark's document, the read that takes the guard's place (which opponents a held-out deck meets, and its bar), and the note above that a held-out deck here is about one third unseen cards where today's guard reads on 79.8%. `heldout` as built pairs held-out decks with each other, and the document may want another pairing.

**The user agreed to six an era the same day, after the draw.** The count is now the user's and the rule of the draw is this session's. The question of training with the identity row dropped is registered as `O-180`.
