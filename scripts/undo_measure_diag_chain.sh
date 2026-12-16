#!/usr/bin/env bash
# What a copy's play leaves in the mainline: the diagnostics of the undo measurement on the tip of the fork
# branch `undo-measure` (registry O-095 and O-100), beside scripts/undo_measure_chain.sh. The measurement of a
# rolled-back step (-Dforkcheck.undo.real=5) plays in a copy of the game at every 5th priority ask, and the
# mainline's trace hash then differs from the baseline's in some games. This chain replays the seeds it is
# given, all of them games whose mainline changed in that pass, three ways:
#   noplay    -Dforkcheck.undo.real.play=off       the copy is made, ended and dropped; nothing is played in it
#   playonly  -Dforkcheck.undo.real.rollback=off   the step is played in the copy; no mark, no rollback, no replay
#   statics   -Dforkcheck.undo.statics=restore     the full measurement, with the static counters put back
# It also proves the tip's jar (data/runs/undo-measure/forge-undo-measure-diag.jar) with every flag off on the
# standing 500 seeds against data/forkcheck/run-20261215-mergefix-baseline (ADR-0142), and exits 1 unless every
# mainline and copy trace hash and every status is identical.
# FORGE_DIR stays ../forge, the checkout at the pin, for the reason scripts/undo_measure_chain.sh gives.
# A pass whose directory exists is not run again; move it away to rerun.
# Launch:
#   uv run python -m anvil.runs launch --name undo-diag-20261216 --dir data/runs/undo-measure/diag \
#     --watch 'data/forkcheck/run-20261216-undo3-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_diag_chain.sh <seed,seed,...>
set -u
SEEDS=${1:?usage: undo_measure_diag_chain.sh <seed,seed,...>}
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
ROOT=$REPO/data/runs/undo-measure
OUT=$ROOT/diag; mkdir -p "$OUT"
JAR=$ROOT/forge-undo-measure-diag.jar
COMMIT=$(cat "$ROOT/forge-undo-measure-diag.commit")
BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
FC=$REPO/data/forkcheck/run-20261216-undo3
NSEEDS=$(echo "$SEEDS" | tr ',' '\n' | grep -c .)
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start jar=$JAR ($COMMIT) sha256=$(sha256sum "$JAR" | cut -c1-16) seeds=$SEEDS ($NSEEDS)"

PIDS=(); DIRS=(); COUNTS=()

start() { # name games jvm_args extra_args
  local name=$1 n=$2 jvm=$3 extra=$4 dir=$FC-$1
  if [[ -e "$dir" ]]; then log "REFUSED: $dir exists"; exit 2; fi
  N_GAMES=$n SEED=20260703 JAR="$JAR" JVM_ARGS="$jvm" EXTRA_ARGS="$extra" \
    bash scripts/forkcheck/run_forkcheck.sh "$dir" >> "$OUT/queue.log" 2>&1
  echo "jar_commit=$COMMIT" >> "$dir/meta.txt"
  PIDS+=("$(cat "$dir/run.pid")"); DIRS+=("$dir"); COUNTS+=("$n")
  log "pass $name started: $n games, jvm_args='$jvm' extra_args='$extra'"
}

rows() { if [[ -f "$1/results.jsonl" ]]; then wc -l < "$1/results.jsonl"; else echo 0; fi; }

await() { # waits for every started JVM to exit; a JVM that has its rows and lingers is left after ten minutes
  local i working lingering line waited=0
  while :; do
    working=0; lingering=0; line=""
    for i in "${!PIDS[@]}"; do
      line+=" $(basename "${DIRS[$i]}")=$(rows "${DIRS[$i]}")"
      if [[ -d /proc/${PIDS[$i]} ]]; then
        if [[ "$(rows "${DIRS[$i]}")" -lt "${COUNTS[$i]}" ]]; then working=$((working + 1))
        else lingering=$((lingering + 1)); fi
      fi
    done
    echo "$(date -Iseconds)$line" >> "$OUT/progress.log"
    if [[ $working -eq 0 ]]; then
      if [[ $lingering -eq 0 ]]; then break; fi
      waited=$((waited + 1))
      if [[ $waited -gt 60 ]]; then log "WARNING: $lingering JVMs have their rows and have not exited"; break; fi
    fi
    sleep 10
  done
  PIDS=(); DIRS=(); COUNTS=()
}

start proof 500 "" ""
start noplay "$NSEEDS" "-Dforkcheck.undo.real=5 -Dforkcheck.undo.real.play=off" "-seeds $SEEDS"
start playonly "$NSEEDS" "-Dforkcheck.undo.real=5 -Dforkcheck.undo.real.rollback=off" "-seeds $SEEDS"
start statics "$NSEEDS" "-Dforkcheck.undo.real=5 -Dforkcheck.undo.statics=restore" "-seeds $SEEDS"
await
uv run python scripts/forkcheck/compare.py "$FC-proof" --baseline "$BASE" > "$FC-proof/compare.txt" 2>&1
uv run python scripts/undo_measure_report.py --require-identical --proof "$FC-proof" --noop /nonexistent \
  --real /nonexistent --copydiff /nonexistent > "$OUT/report.txt" 2>&1
rc=$?
cat "$OUT/report.txt" | tee -a "$OUT/queue.log"
log "side files written with the flags off: $(ls "$FC-proof" | grep -c 'results.jsonl\.')"
uv run python scripts/undo_measure_report.py --diag "$FC" --real-shards "$REPO/data/forkcheck/run-20261216-undo-real" \
  2>&1 | tee "$OUT/diag.txt" | tee -a "$OUT/queue.log"
for name in noplay playonly statics; do
  n=$(rows "$FC-$name")
  [[ "$n" -eq "$NSEEDS" ]] || { log "INCOMPLETE: $name has $n rows of $NSEEDS"; rc=1; }
done
log "chain done rc=$rc"
[[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
exit $rc
