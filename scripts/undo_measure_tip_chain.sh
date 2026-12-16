#!/usr/bin/env bash
# The proof of the tip of the fork branch `undo-measure`, and what a copy's play leaves in the mainline
# (registry O-095 and O-100), beside scripts/undo_measure_chain.sh. The tip's jar is
# data/runs/undo-measure/forge-undo-measure-tip.jar beside its commit.
#
#   proof              one JVM, every flag off, the standing 500 seeds -> data/forkcheck/run-20261216-undo5-proof;
#                      every mainline and copy trace hash and every status is compared with
#                      data/forkcheck/run-20261215-mergefix-baseline (ADR-0142). Exit 1 unless all are identical.
#   variants <seeds>   The measurement of a rolled-back step (-Dforkcheck.undo.real=5) plays in a copy of the
#                      game at every 5th priority ask, and the mainline's trace hash then differs from the
#                      baseline's in some games. The seeds given, games whose mainline changed in that pass, are
#                      replayed five ways, each in its own JVM, one after another:
#     noplay            -Dforkcheck.undo.real.play=off      the copy is made, ended and dropped; nothing is played
#     playonly          -Dforkcheck.undo.real.rollback=off  the step is played in the copy; no mark, no rollback
#     statics           -Dforkcheck.undo.statics=restore    the full measurement, the static counters put back
#     nostack           -Dforkcheck.undo.real.stack=off     the full measurement on copies made without the stack
#     playonly-nostack  both of the last two switches       plain play in a copy made as the search makes its own
# FORGE_DIR stays ../forge, the checkout at the pin, for the reason scripts/undo_measure_chain.sh gives.
# A pass whose directory exists is not run again; move it away to rerun.
# Launch:
#   uv run python -m anvil.runs launch --name undo-tip-proof-20261216 --dir data/runs/undo-measure/tip-proof \
#     --watch 'data/forkcheck/run-20261216-undo5-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_tip_chain.sh proof
#   uv run python -m anvil.runs launch --name undo-tip-variants-20261216 --dir data/runs/undo-measure/tip-variants \
#     --watch 'data/forkcheck/run-20261216-undo5-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_tip_chain.sh variants <seed,seed,...>
set -u
MODE=${1:?usage: undo_measure_tip_chain.sh proof | variants <seed,seed,...>}
SEEDS=${2:-}
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
ROOT=$REPO/data/runs/undo-measure
OUT=$ROOT/tip-$MODE; mkdir -p "$OUT"
JAR=$ROOT/forge-undo-measure-tip.jar
COMMIT=$(cat "$ROOT/forge-undo-measure-tip.commit")
BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
FC=$REPO/data/forkcheck/run-20261216-undo5
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start mode=$MODE jar=$JAR ($COMMIT) sha256=$(sha256sum "$JAR" | cut -c1-16) seeds=$SEEDS"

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

case "$MODE" in
  proof)
    start proof 500 "" ""
    await
    uv run python scripts/forkcheck/compare.py "$FC-proof" --baseline "$BASE" > "$FC-proof/compare.txt" 2>&1
    uv run python scripts/undo_measure_report.py --require-identical --proof "$FC-proof" --noop /nonexistent \
      --real /nonexistent --copydiff /nonexistent > "$OUT/report.txt" 2>&1
    rc=$?
    cat "$OUT/report.txt" | tee -a "$OUT/queue.log"
    log "side files written with the flags off: $(ls "$FC-proof" | grep -c 'results.jsonl\.')"
    ;;
  variants)
    [[ -n "$SEEDS" ]] || { log "no seeds given"; exit 2; }
    NSEEDS=$(echo "$SEEDS" | tr ',' '\n' | grep -c .)
    R="-Dforkcheck.undo.real=5"
    # one JVM at a time, so that a timed pass running beside this chain has one neighbour and not five
    start noplay "$NSEEDS" "$R -Dforkcheck.undo.real.play=off" "-seeds $SEEDS"; await
    start playonly "$NSEEDS" "$R -Dforkcheck.undo.real.rollback=off" "-seeds $SEEDS"; await
    start statics "$NSEEDS" "$R -Dforkcheck.undo.statics=restore" "-seeds $SEEDS"; await
    start nostack "$NSEEDS" "$R -Dforkcheck.undo.real.stack=off" "-seeds $SEEDS"; await
    start playonly-nostack "$NSEEDS" "$R -Dforkcheck.undo.real.rollback=off -Dforkcheck.undo.real.stack=off" "-seeds $SEEDS"; await
    uv run python scripts/undo_measure_report.py --diag "$FC" \
      --real-shards "$REPO/data/forkcheck/run-20261216-undo-real" 2>&1 | tee "$OUT/report.txt" | tee -a "$OUT/queue.log"
    rc=0
    for name in noplay playonly statics nostack playonly-nostack; do
      n=$(rows "$FC-$name")
      [[ "$n" -eq "$NSEEDS" ]] || { log "INCOMPLETE: $name has $n rows of $NSEEDS"; rc=1; }
    done
    ;;
  *) echo "unknown mode $MODE" >&2; exit 2 ;;
esac
log "chain done rc=$rc"
[[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
exit $rc
