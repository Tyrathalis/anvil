# Independent review of v2's training side, before the first fit (an Opus instance, 2026-12-25)

**Doc status:** record · written 2026-12-25 · an Opus instance at Anvil `76de24d3`, on the CPU, in a copy, briefed to break the trainer by experiment and to plant faults. The report is condensed. The launching session checked finding 1 in the pilot fit's logs and by a read of its own, and repeated eleven planted faults. Astra reviewed the same code apart ([review](gpt-v2-training-review-2026-12-25.md)).

**Verdict.** Do not launch the first fit with the default recipe. The data path is sound; the recipe has one real fault.

## Findings

1. **The value head learns by heart who won the games of the current block, and its gradient goes into the trunk** (high; confirmed). A seat's game gives about 260 examples with one outcome, and the same 256 games are served for about 500 steps. In the pilot fit the value loss an example fell from 0.697 to 0.03 within a block and stood at 0.889 over the first ten steps of the next. Its gradient on leaves and trunk was larger than the policy's at 14 of 18 logged steps (12 of 18 by the launching session's own sum of the two). All 900 steps were clipped, at a median norm of 5.0, since the constants stay at 64 at batch 256. Held out, the pilot's value loss was 1.66 on 690 positions of 70 games, and 1.86 on 3,858 positions of 8 games in the launching session's read; a half to everything gives 0.693. In a small network, one seed, the policy's held-out surprise at step 400 was 0.622 with the value cut from the trunk and 0.658 with it joined.
2. **A set's surprise holds an order the network is not shown** (medium; confirmed). For `attack` order alone is 0.82 of the prior's 2.18 nats on 40 games, so the bar of half asks the network to cut the rest to about a fifth.
3. **A loss that is no number destroys the network and is committed** (medium). Fixed 12-25.
4. **A fit started while its games are being made reads the wrong ones and cannot resume** (medium). Fixed 12-25.
5. **Smaller.** Nothing applied the bar or its floors (fixed). A damaged record could raise past the reader (fixed). `serve.load` does not pass on `max_history`, harmless while it is unset (open). Each seat's teacher has one of four AI profiles and the network is not told which, so it learns a mixture (note).

The reviewer's test of finding 1 at full size, for an idle GPU. The constants stay at 64, so one thing changes against the pilot's fit; both states are then read on the same games.

```bash
uv run python scripts/v2_train.py --store data/runs/v2-pilot-gen-20261225-085353 --run data/training/v2-pilot-fit-vstop --iterations 3 --steps 300 --batch 256 --value-stopgrad true
```

## Planted faults

34 were planted and 11 passed the tests: the shuffle inside a block, of games, by pass and by block; the clip; a void game's outcome in the value loss; the count of positions over a limit; the teacher's set not sorted; the prior of another task; the decoder's second look at sets; the lead's bound not taken by game. Ten of the eleven, and the check of finding 3, now fail a test. The count of positions over a limit has none.

## Sound, by experiment

- **Labels:** 66,221 examples of 120 held-out games match the raw records' picks.
- **The stream:** each example once a pass over two passes of 18 games, and the same after three resumes with other worker counts.
- **Cut batches** differ from the whole one by 5e-7 in gradient at full size. Half precision on the CPU differs by 0.5%.
- **Training and serving:** the same encoding on all 6,215 shared asks of 12 games.
- **Seeds:** none held out is trained on.

**Not checked:** half precision on the GPU, the extended tables, the outcome source beyond its tests, precons, and whether a fit at full size learns a set's order.
