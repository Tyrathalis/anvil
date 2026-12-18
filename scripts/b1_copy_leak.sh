#!/usr/bin/env bash
# Build 1 of M14 (registry O-126): what a played GameCopier copy writes into the game it was copied from.
#
#   bash scripts/b1_copy_leak.sh <tag>
#
# The 12-16 measurement's pass (docs/ops/undo-measurement-2026-12-16.md, section 5) on a Build 1 jar,
# data/runs/m14-b1/forge-b1-<tag>.jar: at every fifth priority ask of the standing 500 forkcheck seeds a copy
# is made, a step of one to three priority asks is played in it with no rollback, the copy is dropped, and
# the mainline is snapshotted before the copy and after. A name that differs is state the copy shares with
# the mainline and wrote, or state the copier itself changes. 5 JVMs of 100 seeds.
# The read is scripts/undo_measure_report.py --maindiff; the mainline's hashes are compared with the pin's
# baseline, and a mainline that is not the baseline's is a copy that changed its original's play.
# Launch:
#   uv run python -m anvil.runs launch --name b1-copy-leak-<tag> --dir data/runs/m14-b1/leak-<tag> \
#     --watch 'data/forkcheck/run-b1-leak-<tag>' --launched-by '<name> [<ref>]' --stall-min 60 \
#     -- bash scripts/b1_copy_leak.sh <tag>
set -u
TAG=${1:?usage: b1_copy_leak.sh <tag>}
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
WT=${WT:-$REPO/../forge-b1}; B1=$REPO/data/runs/m14-b1; OUT=$B1/leak-$TAG; mkdir -p "$OUT"
JAR=$B1/forge-b1-$TAG.jar; BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
DIR=$REPO/data/forkcheck/run-b1-leak-$TAG; SEED0=20260703; TOTAL=${TOTAL:-500}; SHARDS=${SHARDS:-5}
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
[[ -e "$DIR" ]] && { log "REFUSED: $DIR exists"; exit 2; }
want=$(cat "${JAR%.jar}.commit"); head=$(git -C "$WT" rev-parse HEAD)
[[ -z "$(git -C "$WT" status --porcelain)" ]] || { log "the worktree $WT is not clean"; exit 2; }
if [[ "$want" != "$head" ]]; then
  git -C "$WT" diff --quiet "$want" "$head" -- forge-gui/res || { log "forge-gui/res differs"; exit 2; }
  export ANVIL_ALLOW_JAR_MISMATCH=1
fi
mkdir -p "$DIR"; per=$((TOTAL / SHARDS)); pids=()
for ((k = 0; k < SHARDS; k++)); do
  N_GAMES=$per SEED=$((SEED0 + k * per)) JAR="$JAR" FORGE_DIR="$WT" \
    JVM_ARGS="-Dforkcheck.undo.real=5 -Dforkcheck.undo.real.rollback=off -Dforkcheck.undo.real.maindiff=on" \
    bash scripts/forkcheck/run_forkcheck.sh "$DIR/shard-$k" >> "$OUT/queue.log" 2>&1
  [[ -f "$DIR/shard-$k/run.pid" ]] || { log "shard $k did not start"; exit 1; }
  pids+=("$(cat "$DIR/shard-$k/run.pid")")
done
log "started $SHARDS JVMs of $per seeds, jar $want"
for p in "${pids[@]}"; do
  while [[ -d /proc/$p ]]; do sleep 20; echo "$(date -Iseconds) $(cat "$DIR"/shard-*/results.jsonl 2>/dev/null | wc -l)" >> "$OUT/progress.log"; done
done
: > "$DIR/results.jsonl"
for ((k = 0; k < SHARDS; k++)); do cat "$DIR/shard-$k/results.jsonl" >> "$DIR/results.jsonl"; done
{ cat "$DIR/shard-0/meta.txt"; echo "shards=$SHARDS"; } > "$DIR/meta.txt"
n=$(wc -l < "$DIR/results.jsonl")
uv run python scripts/forkcheck/compare.py "$DIR" --baseline "$BASE" > "$DIR/compare.txt" 2>&1
uv run python scripts/undo_measure_report.py --top 60 --proof /nonexistent --noop /nonexistent --real /nonexistent \
  --copydiff /nonexistent --maindiff "$DIR" > "$OUT/report.txt" 2>&1
log "rows=$n; $(grep -m1 'identical' "$DIR/compare.txt"); report $OUT/report.txt ($(wc -l < "$OUT/report.txt") lines)"
[[ "$n" -eq "$TOTAL" ]] || exit 1
echo OK > "$OUT/DONE"
