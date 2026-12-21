# v2's reader, network, trainer and server

**Doc status:** reference · describes the code under `anvil/v2/` outside `contract/` as it stands; the history is in the [running record](m14-running-record.md), 12-17. It builds to [contracts](v2-contracts.md) section 4 and the frozen [interface](v2-interface.md) at version 5. The user ruled on the decisions in the last section 12-17: all seventeen stand as recommended, three with additions. An Opus instance's review of 12-17 tried to break its proofs, and its three findings are fixed ([review](../ops/opus-v2-build2-review-2026-12-17.md)).

## The path of a position

One piece of code makes a seat's input for training and for serving.

1. **`store.SeatReader`** is fed a game's records in order and holds the contract's `SeatView` for one seat. At each of the seat's asks it gives a `Position`: the view's ask with its observation, the events the seat saw in the last cycle of turns, and the seat's earlier answers that no event shows yet. An ask inside a payment is also given what is left to pay (`paying`): the reader follows the asks' calls up to the nearest payment, then to any payment that one is inside, and gives each one's last `need`, nearest first, while a convoke, delve or waterbend set keeps its own `need` (interface version 6, point 15). A position whose action was undone or rolled back, whose call was asked again, or whose attempt a `drop` mark closed is marked with that mark (`unstood`), and its answer is no pending answer of a later ask (point 16). Nothing of a frame reaches a position but through the view.
2. **`encode.Encoder`** turns a position into arrays. Every token is a bag of typed leaves, and a leaf is a symbol, a number, a card name, a pointer at another token, or an ability key. A leaf's field path is hashed to two rows of one table of 8,192, so the code holds no game vocabulary. A closed record is read against a rule table, and a field with no rule, or a value of a shape its rule does not expect, raises `Unread`; an open value is read by its JSON type. A token is the sum of its leaves, so a list of records keeps each element's place in its path, up to 32 places, and a list of plain values is a set. A symbol is written with its value's type. A position over a registered limit raises `OverLimit` and is refused whole. Two encodings are one input when each token holds the same leaves (`encode.same_input`), and the instruments compare by that.
3. **`batch.collate`** pads positions into a batch and lists every decoder step of every answer.
4. **`net.V2Net`** sums each token's leaves, runs a transformer trunk (width 512, 10 layers, 8 heads at full size), and scores the candidates of one pick at a time.

The tokens of a position, in order, are the state's readout, the globals, the ask, the players, the cards the seat sees, the stack's entries, the cards it knows of and cannot place (one token for an owner and a name, with a count, per `O-111`), the events, the pending answers and the options.

## The network

- **An option is a trunk token.** Its score is the inner product of its trunk output, through a key projection, with a query made of the state's readout, the ask's token and the memory of the picks already taken. Ability text is a leaf of the option's own token.
- **A number is a candidate built after the trunk** from its value, its distance to each end of the range and the two end flags. A range wider than the registered span of 64 is answered coarse and then fine, and is never cut.
- **The stop is a learned candidate** at place 0, open only where the contract's `open_picks` says the answer may end.
- **The memory of pick order** is the sum, over the picks taken, of the picked candidate's vector passed through a layer with its place. Two answers that differ only in order give different queries from the second pick on.
- **Three outputs.** The value head and the allocation head read the state's readout after the trunk's output norm; the allocation head also reads the ask's token. `value_stopgrad` and `alloc_stopgrad` detach a head's input there.
- **Parameter families** are `leaves`, `trunk`, `scorer`, `value` and `alloc`, and a test shows they cover the network. At full size the network has about 43 million parameters beside the frozen text tables.

## Training

- **`sources.py`** holds the decision record and the three sources as directions on the scores. The record is built from what stood (interface version 6, point 16): a position marked `unstood` gives no imitation, policy, value, advantage or importance-ratio row, while the events its answer caused stay in later positions' history. The record counts its rows by who answered, `fault` rows among them, before it drops the rows with no answer, and gives a game's share of fallbacks and handovers among the seat's choices; a game gives an outcome only where its score is not void (a `loop:probe` cap gives none, ADR-0147). It holds the one loss expression of contracts 4.4.3. Everything runs in double precision through one softmax. V-trace takes λ explicitly.
- **`train.Trainer`** steps the imitation and the outcome sources. Every draw is `sample(salt, iteration, step)`, so a run's state is its files and its counters. The engine source's direction is tested and is not wired into a step; its search rows are Build 5's.
- **A whole state** is one directory `iter-NNNN` with the checkpoint, the optimiser's state, a state record and a manifest of hashes written last. `train.clone` copies it whole, with a new salt when one is given. The files a state must hold are named in the code, and a store's reference holds the digests of the tables, the limits, the span and the history window its positions were encoded with, so a corpus made otherwise is not the state's corpus. The manifest guards against accident and is not signed.
- **Gradient-norm rows** are each term's gradient on the whole batch at the loss's own normalisation, by family.

## Serving

- **`serve.Server`** is the session's logic on plain messages, and `transport.Bridge` wraps it in the wire's gRPC service. It reads the wire's records with `SeatReader`, so a served position is the trained one.
- **A stream's games are its own.** The transport holds a game under its worker's name and its stream's number and closes what a stream leaves open when it ends, so a worker that lost its session and opened another never meets what the old one held. A second server is refused a port that is taken.
- **A fault is a reply.** `record`, `trivial_ask`, `unfit`, `memory`, `model_error` and `server_decline` are each raised by a named condition and counted by callback and reason. A task is served only when the checkpoint's fit record says `served`. Nothing a worker sends raises out of the server: every record is read inside a guard, an ask is checked with `contract.check_ask` before it is read, and a batch whose forward pass fails is tried again one position at a time.
- **A sampled answer** is drawn from a generator seeded by the salt, the game's seed, the seat and the ask's count.
- **`alone=True`** serves each position in a batch of its own with deterministic operations, and is the same twice in every number. The batched mode's answers were the same in 10,936 of 10,936 asks; its log probabilities move in the sixth decimal.

## Reads

- **`reads.py` scores a game through `anvil.outcome` and through nothing else.** A win is 1, a rules draw a half for each seat, a cap 0 for every seat, and a void or a stop has no score. A side is read from v2 frames (`game_end`), or from an old-bridge run's `games.jsonl` (`row_ends`) when the side is a reference that played through the old bridge. The two readers give the same outcome on a run that has both: 240 of 240 games of the frame run of 12-17.
- **A paired read joins two sides on seed, decks and seat** and takes the difference over the keys both sides scored (`paired_rows`). It reports what the join lost by cause: keys on one side alone, and keys unscored on a side.
- **A difference is restated with every lost game counted against the arm** (`restated_rows`). A void, unscored, missing or faulted game of the arm scores 0, and such a game of the reference scores 1 for the reference. A verdict that holds only without its lost games is invalid ([plan](m14-plan.md), done when 6). The restatement is the lowest the mean over every key can be. It is no bound on the plain figure: a key the arm lost and the reference lost the game of restates at 0, so a plain figure below zero can restate higher. A rule that the arm is below is registered on the plain figure.
- **A figure has four errors, and its own takes a pairing key as one draw.** Fits read on one set of seeds share each deal, and fits paired with one reference share the reference's game, so their rows are not independent: with F fits on one reference the per-row error is short by about sqrt((F + 1) / 2). `se` is clustered on the key where a key is met twice and is the plain error otherwise, and every t is on it. `se_matchup` is clustered on the two decks. `se_decks` takes the decks as a sample: two games are dependent where they share a deck in either seat (`dyadic_se`). `se_rows` is printed where keys are shared, as the short error.
- **`variance.split` separates a read's variance by source**: the game, the seed's deal where runs share seeds, the deck group, the run and the run by deck. It is a method of moments on half squared differences of pairs of games, with a delete-one-deck jackknife error. A design that cannot separate two sources gets their sum under one name and a line saying so; one run gives no run part, and the report says "not estimable". A component is not cut at zero, and an error of the mean is never under the one with fewer sources. The run part has no jackknife error, since deleting a deck says nothing of how few the fits are; its line gives the range a variance on that many fits is known to within. The deck group is the read seat's deck by default, since a matchup holds both seatings and a seat's score varies little between matchups of one deck. The split has one deck factor and a game has two decks, so its last error (every source, the deck groups too) is not the error of a mean with the decks as a sample; `se_decks` is.
- **`average.py` averages a run's committed iterations** into a directory a reader loads and the trainer refuses to resume from. It reads which tensors are frozen from the network and refuses inputs whose frozen tensors, net, recipe, lineage, stores or run directory differ. `--last N` takes the last N committed iterations and refuses a window with an iteration missing from it. The trainer refuses an average by its kind.

## Instruments

| Instrument | What it proves |
|---|---|
| `scripts/v2_reader_check.py` | A run reads and encodes end to end with no refusal, no unread field and no position over a limit; a mutation audit finds no scalar dropped silently. |
| `scripts/v2_serve_check.py` | How often the batched server's answer differs from the server alone, and that alone is the same twice. |
| `scripts/v2_train.py` | The training driver on stored frames; `--clone-of` and `--salt` clone a run. |
| `scripts/v2_serve.py` | Serves a committed iteration to the fork's workers over the wire (`--alone`, `--sample`, `--deadline-ms`); `--counters` is the server's side of the fault counters, game by game. It also holds the two servers of the wire client's proof: one that answers from a recorded run, and a schedule of injected faults and losses ([v2-controller.md](v2-controller.md), The wire). |
| `scripts/b1_wire_proof.sh`, `scripts/b1_wire_report.py` | The wire client's proof and its reads ([v2-controller.md](v2-controller.md), The proof). |
| `scripts/v2_game_score.py` | A read's score through `anvil.outcome`, with games by kind, caps by reason and voids by cause. Several fits, a reference, the restated difference and the variance split are printed when named. |
| `scripts/v2_arm_close.py` | A v2 arm's closeout packet from its file under `docs/data/arms/`: every read recomputed, every pre-registered rule tested, and nothing published under `--strict` while a run, an expectation or a rule holds ([guide](../data/README.md)). |
| `scripts/avg_ckpts.py` | The weight average of v2 iterations (directories, or `--last N <run>`) or of old checkpoints (files). |

## What rests on the fixture alone

The reads are tested on frames written by hand and on the stock frame run, whose every seat is the engine's own: no real frame holds a model seat, a fault or a void. The drivers that launch a read's games wait on the fork's worker. The frame run's header states no pool and its manifest none either; a read takes a blank pool or format from the run's manifest, and a strict close holds a side that states no pool.

Payment, cost-part and target asks, a model's own answers with their probabilities, a handover's and a fault's answers are in no real frame (`O-119`). The reader, the encoder and the decoder take them from the contract's hand-written fixture, and each is one rule table or one branch to change when the fork's controller writes real ones.

## The build's decisions, as ruled 12-17

Each is how the code stands, with the build session's recommendation. The user accepted every recommendation 12-17 ([record](m14-running-record.md), 12-17 16:45), with the additions marked **Ruled** under 5, 7 and 12.

1. **Leaves with hashed field paths, and no game vocabulary in the code.** Recommended: keep. A new field needs one rule and no new table.
2. **Options inside the trunk.** Every option attends to the state and to the other options, at the cost of a longer sequence (mean 170 tokens, at most 587 in 240 games). Recommended: keep; it is the simpler form and the measured lengths are small.
3. **Pick memory as a sum with the place, not a recurrent cell.** Recommended: keep until a task's whole-answer agreement says otherwise.
4. **Card text and a learned identity, with no structured card features.** Recommended: keep for the first rung, and read the rung's bars by card type before adding any.
5. **A name or an ability key outside its table is a hashed symbol of its own, and is counted.** In 240 games 3.9% of card-name leaves and 5.4% of ability keys were outside. Recommended: keep the fallback, and rebuild the ability table on the fork's final keys (`O-105`) before the first rung. **Ruled:** kept. The fork's cleaning of the ability key is a prerequisite of the first rung, since a key that holds a card's engine id hashes to a new symbol in every game. A split card, which a frame spells "A // B", is read by its first face, as the card table names it. The first rung registers a bar on the share of leaves outside the tables (`O-142`).
6. **The history's window is one cycle of turns of the kinds `events.yaml` marks, with the view's refusals.** Mean 37 events, at most 394. Recommended: keep.
7. **An action's earlier answers are found by the ask's `act`, and where an ask has none, by adjacency:** the same callback, turn and phase with no event between. Recommended: replace the inference with an id on the asks of one engine call at interface version 5 (`O-140`). **Ruled:** version 5 carries the id. The change is made once, with the fork controller's first real frames, when the shapes of payment, cost and target asks are settled too; the inference stands until then.
8. **A teacher's set is learned in the order of the view's places.** Recommended: keep; a set has no order of its own.
9. **The stops list of the game header is not given to the network.** Recommended: keep; contracts 2.10.4 gives it to the environment.
10. **The registered limits:** 2,048 tokens, 32,768 leaves, 1,024 pointers, a number span of 64 and a batch of 65,536 padded tokens. Recommended: keep; the largest position in 240 games is 587 tokens and 4,812 leaves.
11. **Under imitation the value head's target is the seat's final score.** Recommended: keep for the first rung.
12. **A fit record serves a task once the fit has read `fit_min` decisions of it, default 1.** Recommended: the first rung's read sets `served` by its bars, and the count stays as evidence. **Ruled:** the rung's read sets it, against a bar of not dramatically worse than the teacher. A count floor stays under the bar, so a task with too few held-out decisions is unserved and reported as short of data, and the rung's corpus is sized for the rare tasks. Whether a task is served is decided for a whole action where the heuristic plans across callbacks (`O-145`).
13. **A fault's attempted picks count for nothing in the outcome source, and its transition is a step of the environment.** Recommended: keep.
14. **`anvil.outcome.classify_end` reads a loop cap written as `loop:<callback>` in the reason.** Recommended: keep the reader tolerant and fix the writer's spelling (`O-141`).
15. **The alone mode is the proof mode and the batched mode is the default.** Recommended: keep, and run the clone's generation proof alone.
16. **A list of records keeps its places up to 32, and a list of plain values is a set.** Past 32 the places share one path and are counted: in 240 games that is the cards of a `Shown` event and an option's targets, whose names a pointer or the set already gives. A card's list of the attackers it blocks is read as a set. Recommended: keep; give a record a token of its own only where a rung's bars point at a list.
17. **A number in a token is given in single precision.** A value over 2^24 loses its low bits there; the number candidates, which decide an answer, are exact. Recommended: keep.
