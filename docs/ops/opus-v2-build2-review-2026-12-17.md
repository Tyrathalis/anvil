# An Opus instance's review of v2 Build 2 (2026-12-17)

The commit reviewed is `71aacb4` on `claude/m14-build2-8782e1`: the reader, the encoder, the network, the sources, the trainer, the server and its transport under `anvil/v2/`, with their tests ([v2-network.md](../design/v2-network.md)). Astra and Neon are out of quota until 12-19, and an Opus instance briefed to break an instrument is the stand-in the user allowed 12-16. It was a subagent of the build session, run for 14 minutes with command access and told to break the proofs with programs and to report only what it reproduced. It edited nothing in the worktree. Its report and its programs are kept in `data/runs/opus-2026-12-17-v2-build2/`.

**Verdict as given:** the information boundary did not break; the server, the trainer's state check and the encoder each made a claim that did.

**The session's reading:** every finding reproduced, and the three are fixed the same afternoon with a test each. The review's programs were run again on the fixes and no longer break them. The finding that matters most to what the build claimed is the third: the reader check's audit compared arrays in order, so "no field dropped silently" was true of the arrays and not of what the network is given.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| 1. A malformed ask or game record raises out of the server, and through the bridge ends the one serving thread | The review's `serve_attack.py`, `transport_attack.py` and `open_attack.py` were run before and after | Reproduced. Fixed: every path a worker's message takes is read inside a guard, an ask is checked with `contract.check_ask` before it is read, a batch whose forward pass fails is tried again one position at a time, and the bridge's loop cannot end on an exception. After the fix the programs print no raise, the thread is alive and the good ask is answered. 18 new tests in `tests/test_v2_serve.py` and one in `tests/test_v2_transport.py`. |
| 2. `Trainer.load` takes a state that is not whole | The review's `train_attack.py` was run before and after | Reproduced. Fixed: the files a state must hold are named in the code and each must be in the manifest; a file that does not read is refused by name; a store's reference holds the tables' digests, the limits, the span and the history window, so a corpus encoded otherwise is not the state's corpus; a network and a corpus of different tables do not start a run; the driver refuses table flags that differ from the run's. All six cases are refused. A hand that rewrites the manifest with new hashes is not caught, and the module says so: the manifest is a guard against accident and is not signed. |
| 3. Inside a token the network cannot tell which value goes with which record of a list | The review's `bag.py` case (commander damage of 20 and 1, swapped) is a test | Reproduced. Fixed: a list of records keeps each element's place in the path, up to 32 places, as a list of tuples already did. A list of plain values stays a set. The audit and the tests now compare encodings as the network's input (`encode.same_input`), with a token's leaves in no order. The 240-game check was run again on the changed encoder. |
| 4. Values of two JSON types share a symbol; a number over 2^24 loses its low bits in the ask's token | Read in the code | The first is fixed: a symbol is written with its value's type. The second stands: the ask's token gives a number in single precision, and the number candidates, which decide the answer, are exact. A key with a dot in it could still collide with a nested field; no record has one. |

**Not changed.** A card's list of the attackers it blocks (`blk`) is read as a set, so their order is not given. The contract gives the list as aliases and the damage order is asked apart.

## The report as given

## Verdict


I could not break the information boundary. My own swap tests on real version-4 frames changed only what a seat may not see: a global relabelling of every engine id, the names, choices and P/T of unseen cards, hidden `see` parts, the other seat's asks, other seats' `rest`, unshown `top`, the printed text, and dropping or doubling every hidden event. None of them moved one byte of the seat's encodings. A visible change moved 296 of 337 positions. The decoder, V-trace and the sources also held up under fuzzing, independent reimplementations and weakened-code mutants. Three things do break:

- **The server's claim that "a fault is a reply, never an exception" is false.** One malformed ask or game record raises out of `Server.answer`. Through the gRPC bridge, that exception ends the single serving thread, so every worker stops getting answers. It also advances the other games in the same batch without answering them, and their resent asks then die as `record`.
- **The trainer's "a state that is not whole is refused" depends on the manifest describing itself.** A manifest that lists no files loads any `model.pt` or `opt.pt`. A corpus encoded against other tables, or read with another history window, is accepted as "the stores this state was written on".
- **The encoder's "never dropped silently" holds for its arrays but not for the network's input.** A token is the sum of its leaves, so which field belongs with which record inside a list is lost. For example, two commander-damage entries with their amounts swapped give the same network input. The reader-check audit cannot see this, because it compares arrays in order.

## Findings

### 1. One malformed ask or game record crashes the server instead of returning a fault, and through the bridge it stops all serving (high; reproduced)

**Where.**
- `anvil/v2/serve.py:179-191`: `last.get(...)` runs on an unchecked JSON value, and the `except` covers only `Refusal`, `KeyError`, `TypeError` and `ValueError`.
- `serve.py:203-208`: the encoder's non-`Unread` errors are not caught.
- `serve.py:247-261`: only `OutOfMemoryError` and `RuntimeError` from `decode.act` are caught.
- `anvil/v2/transport.py:119-148`: `_loop` has no handler, and `open` catches only `ValueError` (line 131).
- The server never runs `contract.check_ask`, so asks the contract calls malformed get answered.

**Program.** `serve_attack.py` sends single asks built from the fixture. It prints:
```
non-object line: RAISED AttributeError: 'int' object has no attribute 'get'
list line: RAISED AttributeError: 'list' object has no attribute 'get'
deep nesting: RAISED RecursionError: Stack overflow ... while decoding a JSON array
no_max: RAISED KeyError: 'max'                      (dec without "max": raised from decode.act)
form_number: RAISED KeyError: 'lo'                  (form "number" with no lo/hi)
form_number_rev: RAISED ValueError: max() iterable argument is empty   (number ask with lo > hi)
max_str: RAISED TypeError: '>=' not supported between instances of 'int' and 'str'
min_big: answers=[('g', 'model_error', 4)]          (correct)
form_weird: answers=[('g', None, 4)]                (form "weird" is ANSWERED)
opts_dup: answers=[('g', None, 4)]                  (two identical options, which check_ask rejects, is ANSWERED)
batched good+bad: RAISED ValueError max() iterable argument is empty
game h held after the raise: 4 ; its next ask expects first = 4
resend h's ask: [('record', 4)] {'record: the records do not continue the game': 1}
```
The last three lines show the damage to another game. Game `h` was batched with the bad ask. The server fed its readers and moved `held` to 4, then raised before answering it. When the worker resends `h`'s ask with `first=1`, the server faults it as `record` and marks `h` dead.

`encode_types.py` reaches the same raise through the encoder: an observation with `glob.ap: null` gives `server: RAISED TypeError unsupported operand type(s) for -: 'NoneType' and 'int'`. A `player.cnt` given as a list raises `AttributeError`, and `ask.min: null` raises `TypeError`. None of these are `Unread`.

`transport_attack.py` sends the Bridge an Ask whose records are `b"7"`. It prints:
```
Exception in thread v2-serve: ... AttributeError: 'int' object has no attribute 'get'
serving thread alive after a record line '7': False
a good ask after it: no answer in 3 s
```
`open_attack.py` shows that the GameOpen path kills the thread the same way. A body of `5` raises `AttributeError`, a record with no `players` raises `KeyError`, and `players: 3` raises `TypeError`. None of these is the `ValueError` that `_loop` absorbs.

**How sure.** Certain: every line above was printed by running the program. The frames the fork writes today are probably well formed, so the practical trigger is a writer bug or a schema change. The design promise, though, is a named fault, and one bad message from one worker stops every worker's games.

### 2. `Trainer.load` accepts states that are not whole (medium-high; reproduced)

**Where.** `anvil/v2/train.py:511-522` and `train.py:481-482`.
- `check_manifest` trusts the manifest's own `reads` list. It never requires that `STATE_FILES` be listed, so an empty manifest verifies nothing.
- `load` compares only `corpus.reference()`: run name, index hashes, game and example counts. It does not compare the tables, the span or the history window the corpus was encoded with.
- `scripts/v2_train.py:86` builds the resumed corpus from the command-line `--cards` and `--abilities`, while `load` builds the network from the stems stored in `state.json`. Nothing checks that the two agree.

**Program.** `train_attack.py` writes two iterations, then:
```
A0 swapped model.pt, manifest untouched: refused: ... is not the file the manifest names     (correct)
A1 swapped model.pt, manifest {files:{}, reads:[]}: LOADED (counters 2, step 6)
B swapped opt.pt, dropped from the manifest: LOADED (counters 2, step 6)
B2 truncated opt.pt, dropped from the manifest: raised RuntimeError: PytorchStreamReader failed ...   (not StateError)
C: positions whose table rows differ between the two corpora: 90 of 90
C a corpus encoded against permuted tables: LOADED (counters 2, step 6)
D a corpus read with max_history=3 (the state's recipe has None): LOADED (counters 2, step 6)
```
`train_d_check.py` confirms that D is a real difference: 36 of 90 positions encode differently, and the two corpora give equal references (`True`).

**How sure.** Certain for A1, B and C. A1 and B need a hand-edited manifest, so they matter only if the manifest is meant to guard against more than accidental damage. C is the case that can happen in normal use: a resume with another `--cards` stem trains on misaligned card rows with no error. A fix would be to require `set(STATE_FILES) <= set(manifest["reads"])` and to put the tables' stems or hashes, the span and `max_history` into the store reference that `load` compares.

### 3. Inside a token, the network cannot tell which value belongs with which record in a list (medium; reproduced)

**Where.** `anvil/v2/encode.py:253-261` (a list with no nested list writes every element under `path[]`), `encode.py:225-252` (a dict's fields become independent leaves of the same token) and `anvil/v2/net.py:225-227` (a token is `index_add` of its leaves, which is a sum). Two records `{e: A, n: 20}, {e: B, n: 1}` and `{e: A, n: 1}, {e: B, n: 20}` give the same multiset of leaves, so the network gets the same token.

**Program.** `bag.py` takes a real position from the v4 run and sets player 0's `cdmg` (commander damage, one entry per commander, with partners in the pool) to the two orders above:
```
leaf arrays equal: False
network tokens equal: 4.440892098500626e-16        (float summation order only)
max |trunk out diff|: 1.3322676295501878e-15
control max |trunk out diff|: 0.04581794509304138  (20/1 against 20/2)
```
The arrays differ only in leaf order. That is why `scripts/v2_reader_check.py`'s mutation audit (`_same`, which compares arrays with `np.array_equal`) counts these as read. The network's input is still identical, so "who dealt 20" is lost.

The same flattening applies to every list of records in the real data:
- `opts[].occ.cause[]`: which `k` goes with which `r`
- `ev.f.cards[]` and `ev.f.attackers[]`: which name goes with which alias, when the alias resolves to `absent`
- `stack[].tgt[]` and `opts[].f.tg[]`
- `card.blk` (the `aliases` rule), which keeps the set of blocked attackers but not their order

**How sure.** Certain for the mechanism and for `cdmg`. How much it matters per field is a judgement call. `cdmg` with partner commanders is a lethality fact the seat is given and cannot recover elsewhere. A fix is to give a list of records the same indexed places that a list of lists already gets, or to make each record its own token.

### 4. Smaller items (low; reproduced)

- **Values of different JSON types can share one symbol.** `_sym` formats `f"{path}={value}"`, so `True` and `"True"`, and `None` and `"None"`, give one symbol. A key that contains a dot collides with a nested dict (`{"a.b": 1}` against `{"a": {"b": 1}}`). I saw no such values in the real data. Shown by reading `encode.py:188-192, 262-263`; I did not write a program for it.
- **`leaf_num` is `float32` (`encode.py:432`).** An ask's `lo`/`hi` or any number above 2^24 loses its low bits in the ask token. The number candidates are not affected: `number_collapse.py` shows that every level of 0..2^31-1 keeps 64 distinct feature rows, because the features are computed in float64.

## What I attacked and could not break

- **Swap test on real frames** (`swap.py`, `swap_control.py`, `swap_count.py`). I applied seven kinds of mutation to records only the other seat may see: a global engine-id permutation, unseen names/choices/P-T, hidden `see` parts, the other seat's decs, other seats' `rest`, unshown `top`, and the label, engine and ability text. I also dropped or doubled every hidden event, which tests whether the count of hidden things leaks through the window, the pending answers or alias numbering. Every case gave 0 differing positions, over 8 real games, both seats, seven mutations each: 112 of 112 runs were identical (`swap8.out`). The drop and double test covered 4 games and 8 seat-games. The controls show that the mutations touched 61 to 2,992 records each, and that a visible name change moved 296 of 337 positions.
- **Served position against trained position** (`served_vs_trained.py`). 1,301 asks of 3 real games, served with both seats given to the model, encode byte-identically to `read_seat`'s positions.
- **Hash collisions** (`hashes.py`). 6 real games with the real tables use 510 distinct path strings, and no two share the same pair of rows. The expected number of colliding pairs at this size is 0.004.
- **Decoder fuzz** (`decode_fuzz.py`). I ran 380 asks, greedy and sampled: sets with every min/max, repeated picks, budgets (with and without repeats), orders, `one`, and numbers with lo == hi up to 2^33-wide ranges and negative ends. `act` never returned an answer `check_answer` rejects, never looped, and always matched `decoder_steps`. Its summed log probability equals the teacher-forced one within 1e-8.
- **The charter's order test is real** (`order_mutant.py`). A network whose answer memory ignores the pick's place fails `test_two_answers_that_differ_only_in_order_are_two_answers`.
- **V-trace** (`vtrace_edges.py`). An independent recursion (Espeholt eq. 1, no discount, reward at the end) over lengths 1, 2 and 5, lambda 0, 0.3 and 1, three clip pairs and partly acted traces agrees to within 8.9e-16. Length 0 returns empty tensors.
- **Source tests against weakened code** (`plug/mutants.py`, run with `MUTANT=<name> PYTHONPATH=plug uv run pytest -p mutants tests/test_v2_sources.py tests/test_v2_train.py`). The test suite caught every weakened variant: the outcome without its ratio, the outcome with a flipped sign, V-trace with the ratio on environment steps, a missing lambda, the rho clip used for c, an unclipped c, no rho on delta, no lambda mix in the advantage, the own target in the advantage, the log ratio without mu, a float32 softmax, and the engine with no tilt. The one mutant that survived, `engine_target` without `& open_`, is equivalent: `engine_closed.py` shows `tilt_batch` already gives a closed candidate zero.
- **`alone=True` on the GPU** (`alone_gpu.py`) serves the fixture with no fault even with `CUBLAS_WORKSPACE_CONFIG` unset.
