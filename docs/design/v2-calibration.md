# The outcome's calibration: what the main run would learn from

**Doc status:** living · the plan and results of Build 3's calibration ([m14-plan.md](m14-plan.md), Build 3, item 5). The first reads are planned 12-28, with their rules written before the games were read.

The main run learns from games the network plays with its answers drawn, and not from the heuristic. These reads look at that signal before any weight moves (`O-235`, `O-237`, `O-238`).

## The games

`v2-sampled-1`: 1,000 games by `v2-rung-46080/iter-0024`, every answer drawn at temperature 1, on seed base 20290101, which is this calibration's alone. Half are self-play, and half are against the heuristic with a quarter of all from each seat. The network plays the 28 tasks its held-out read let through. No strength is read from these games. The driver is `scripts/v2_sampled_play.sh` and the instrument is `scripts/v2_outcome_probe.py`.

## The three reads and their rules (written 12-28, before the games were read)

An error is over games, and the two seats of a self-play game are one draw. The values and advantages are the state `data/training/v2-value-branch/net`'s.

1. **Does dropping the answers that did not stand push the policy by itself?** An answer the engine undid is in no gradient today. Two directions of the policy are read, play against pass and a sharper payment.
   - *The instrument's own check:* over all the answers drawn, a constant advantage gives no push. If it gives one past three errors, the read is void until that is explained.
   - *The rule:* the filter's own part is the push of the real advantages over the answers that stood, less their push over all the answers drawn. If its 95% interval leaves out zero in either direction, the outcome source is to learn from every answer drawn, the undone ones among them. Such an answer then has the advantage of what came of it, which is a return to about the same position, and no penalty.
2. **Where is the noise?** The policy's whole gradient is taken game by game and split by task and by how sure the network was. This read prices the games an update needs. No task is thinned or dropped on it alone.
3. **Does the pull help the value on the games it will learn from?** The value alone is fitted on half the games and read on the other half, both ways, with a pull of 0 and of 0.3 from the same start.
   - *The rule:* at the main run's trace of 0.97, the pull is kept if its cross-entropy after the last pass is lower than without it by more than twice the paired error. Otherwise the main run goes without.
   - A short fit of the value alone opens the main run if the arm the rule picks reads better than the start by more than twice its error.
