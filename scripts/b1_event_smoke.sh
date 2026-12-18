#!/usr/bin/env bash
# Build 1 of M14 (m14-plan.md, the fork's second commit; contracts 3.2.10): the event subscriber's smoke.
# The same heuristic games twice on one seed base, with the subscriber off and then on, so the report can
# give the event stream's size, its longest sequences, the workers' memory and the games an hour with and
# without it (scripts/b1_event_smoke_report.py). Both seats are the heuristic through the old bridge's
# recorder; nothing is served.
# Launch (timings want a quiet box):
#   uv run python -m anvil.runs launch --name b1-event-smoke --dir data/runs/m14-b1/event-smoke --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/b1-ev-*' --stall-min 30 \
#     -- bash scripts/b1_event_smoke.sh
set -u -o pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
WT=${WT:-$REPO/../forge-b1}; OUT=${OUT:-$REPO/data/runs/m14-b1/event-smoke}; mkdir -p "$OUT"
JAR=${JAR:-$REPO/data/runs/m14-b1/forge-b1-events.jar}; GAMES=${GAMES:-240}; WORKERS=${WORKERS:-12}
PAIRS=data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
# off2 is the off arm again: what two launches of one jar differ in is the null the on arm is read against.
# ARMS=off2 KEEP=1 adds an arm to a smoke already run. JVM_BASE gives every arm JVM options, with OUT and SUF
# to keep such a smoke apart (the fixed identity hash: JVM_BASE="-XX:+UnlockExperimentalVMOptions -XX:hashCode=2").
[[ -n "${KEEP:-}" ]] || : > "$OUT/arms.txt"
for arm in ${ARMS:-off on off2}; do
  opts="${JVM_BASE:-}"; [[ $arm == on ]] && opts="$opts -Danvil.v2.ev=1"
  log "arm $arm: $GAMES games, $WORKERS workers, jvm opts '$opts'"
  ts0=$(date -Iseconds)
  FORGE_DIR="$WT" ANVIL_EXTRA_JVM_OPTS="$opts" uv run python -m anvil.bridge.harness launch \
    --pairs-file "$PAIRS" --games "$GAMES" --games-per-pair 1 --workers "$WORKERS" \
    --bridge local-random --bridge-seats 2 --obs --census --no-tape \
    --purpose "b1-ev${SUF:-}-$arm" --seed-base 20261218 --jar "$JAR" >> "$OUT/$arm.log" 2>&1 \
    || { log "arm $arm FAILED (see $OUT/$arm.log)"; exit 1; }
  ts1=$(date -Iseconds)
  run=$(ls -d data/runs/b1-ev${SUF:-}-$arm-2* | tail -1)
  echo "$arm $run $ts0 $ts1" >> "$OUT/arms.txt"
  log "arm $arm done: $run"
done
uv run python scripts/b1_event_smoke_report.py "$OUT" | tee "$OUT/report.txt" || { log "the report FAILED"; exit 1; }
echo OK > "$OUT/DONE"
