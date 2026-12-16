#!/usr/bin/env bash
# What carries a copy's play into the mainline (registry O-095 and O-100), beside scripts/undo_measure_chain.sh
# and scripts/undo_measure_tip_chain.sh. The jar is data/runs/undo-measure/forge-undo-measure-leak.jar beside
# its commit, the fifth of the fork branch `undo-measure`, which adds two switches to the measurement of a
# rolled-back step (-Dforkcheck.undo.real=5):
#   -Dforkcheck.undo.real.maindiff=on  the mainline is snapshotted before each copy is made and after the copy
#                                      is dropped, and what differs in its own objects is named
#   -Dforkcheck.undo.real.unshare=on   every card of the copy gets hidden-keyword lists of its own before the
#                                      copy plays (Card.copyFrom gives it the mainline's lists)
# One launch runs, with at most three JVMs at a time:
#   proof              one JVM, every flag off, the standing 500 seeds -> data/forkcheck/run-20261216-undo6-proof;
#                      every mainline and copy trace hash and every status is compared with
#                      data/forkcheck/run-20261215-mergefix-baseline (ADR-0142).
#   four replays of the seeds given (games whose mainline changed under the measurement), one JVM after another,
#   beside the proof:
#     unshare            the full measurement, the copy's lists its own
#     unshare-playonly   play in the copy with no rollback, the copy's lists its own, the mainline snapshotted
#     maindiff-playonly  play in the copy with no rollback, the mainline snapshotted
#     maindiff-noplay    the copy made and dropped, the mainline snapshotted
#   maindiff           after the proof: two JVMs of 250 seeds, play in the copy with no rollback and the mainline
#                      snapshotted around each copy -> data/forkcheck/run-20261216-undo6-maindiff
# Exit 1 unless the proof is identical and every pass has its rows.
# FORGE_DIR stays ../forge, the checkout at the pin, for the reason scripts/undo_measure_chain.sh gives.
# A pass whose directory exists is not run again; move it away to rerun.
# UNDO_FC, UNDO_OUT and UNDO_TOTAL redirect a dry run.
# Launch:
#   uv run python -m anvil.runs launch --name undo-leak-20261216 --dir data/runs/undo-measure/leak \
#     --watch 'data/forkcheck/run-20261216-undo6-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_leak_chain.sh <seed,seed,...>
set -u
SEEDS=${1:?usage: undo_measure_leak_chain.sh <seed,seed,...>}
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
ROOT=$REPO/data/runs/undo-measure
OUT=${UNDO_OUT:-$ROOT/leak}; mkdir -p "$OUT"
JAR=$ROOT/forge-undo-measure-leak.jar
COMMIT=$(cat "$ROOT/forge-undo-measure-leak.commit")
BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
FC=${UNDO_FC:-$REPO/data/forkcheck/run-20261216-undo6}
SEED0=20260703; TOTAL=${UNDO_TOTAL:-500}
NSEEDS=$(echo "$SEEDS" | tr ',' '\n' | grep -c .)
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start jar=$JAR ($COMMIT) sha256=$(sha256sum "$JAR" | cut -c1-16) seeds=$SEEDS"

rows() { if [[ -f "$1/results.jsonl" ]]; then wc -l < "$1/results.jsonl"; else echo 0; fi; }

PIDS=(); DIRS=(); COUNTS=()

start() { # name shards jvm_args: the standing seeds in shards
  local name=$1 n=$2 jvm=$3 dir=$FC-$1 per=$((TOTAL / $2)) k
  if [[ -e "$dir" ]]; then log "REFUSED: $dir exists"; exit 2; fi
  mkdir -p "$dir"
  for ((k = 0; k < n; k++)); do
    local sd=$dir/shard-$k
    N_GAMES=$per SEED=$((SEED0 + k * per)) JAR="$JAR" JVM_ARGS="$jvm" \
      bash scripts/forkcheck/run_forkcheck.sh "$sd" >> "$OUT/queue.log" 2>&1
    echo "jar_commit=$COMMIT" >> "$sd/meta.txt"
    PIDS+=("$(cat "$sd/run.pid")"); DIRS+=("$sd"); COUNTS+=("$per")
  done
  log "pass $name started: $n JVMs of $per seeds, jvm_args='$jvm'"
}

await() { # waits for every JVM of start() to exit; one that has its rows and lingers is left after ten minutes
  local i working lingering line waited=0
  while :; do
    working=0; lingering=0; line=""
    for i in "${!PIDS[@]}"; do
      line+=" $(basename "$(dirname "${DIRS[$i]}")")/$(basename "${DIRS[$i]}")=$(rows "${DIRS[$i]}")"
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

replay() { # name jvm_args: the seeds given, in one JVM, waited for here
  local name=$1 jvm=$2 dir=$FC-$1 pid waited=0
  if [[ -e "$dir" ]]; then log "REFUSED: $dir exists"; exit 2; fi
  N_GAMES=$NSEEDS SEED=$SEED0 JAR="$JAR" JVM_ARGS="$jvm" EXTRA_ARGS="-seeds $SEEDS" \
    bash scripts/forkcheck/run_forkcheck.sh "$dir" >> "$OUT/queue.log" 2>&1
  echo "jar_commit=$COMMIT" >> "$dir/meta.txt"
  pid=$(cat "$dir/run.pid")
  log "replay $name started: $NSEEDS games, jvm_args='$jvm'"
  while [[ -d /proc/$pid ]]; do
    if [[ "$(rows "$dir")" -ge "$NSEEDS" ]]; then
      waited=$((waited + 1))
      if [[ $waited -gt 60 ]]; then log "WARNING: replay $name has its rows and has not exited"; break; fi
    fi
    sleep 10
  done
  log "replay $name ended: rows=$(rows "$dir")"
}

merge() { # name: the shards' files, in seed order, as one run
  local name=$1 dir=$FC-$1 sd k
  : > "$dir/results.jsonl"
  for ((k = 0; ; k++)); do
    sd=$dir/shard-$k
    [[ -d "$sd" ]] || break
    cat "$sd/results.jsonl" >> "$dir/results.jsonl"
  done
  { cat "$dir/shard-0/meta.txt"; echo "shards=$(ls -d "$dir"/shard-* | wc -l)"; } > "$dir/meta.txt"
  uv run python scripts/forkcheck/compare.py "$dir" --baseline "$BASE" > "$dir/compare.txt" 2>&1
  log "pass $name merged: rows=$(wc -l < "$dir/results.jsonl") ($(tail -n 3 "$dir/compare.txt" | tr '\n' ' '))"
}

R="-Dforkcheck.undo.real=5"
start proof 1 ""
replay unshare "$R -Dforkcheck.undo.real.unshare=on"
replay unshare-playonly "$R -Dforkcheck.undo.real.rollback=off -Dforkcheck.undo.real.unshare=on -Dforkcheck.undo.real.maindiff=on"
replay maindiff-playonly "$R -Dforkcheck.undo.real.rollback=off -Dforkcheck.undo.real.maindiff=on"
replay maindiff-noplay "$R -Dforkcheck.undo.real.play=off -Dforkcheck.undo.real.maindiff=on"
await
merge proof
start maindiff 2 "$R -Dforkcheck.undo.real.rollback=off -Dforkcheck.undo.real.maindiff=on"
await
merge maindiff

uv run python scripts/undo_measure_report.py --require-identical --proof "$FC-proof" \
  --noop /nonexistent --real /nonexistent --copydiff /nonexistent > "$OUT/report.txt" 2>&1
rc=$?
uv run python scripts/undo_measure_report.py --diag "$FC" \
  --real-shards "$REPO/data/forkcheck/run-20261216-undo-real" >> "$OUT/report.txt" 2>&1
uv run python scripts/undo_measure_report.py --maindiff "$FC-maindiff" --top 400 >> "$OUT/report.txt" 2>&1
grep -v "    seed \|  DIFF seed" "$OUT/report.txt" | cut -c1-240 | tee -a "$OUT/queue.log"
for name in unshare unshare-playonly maindiff-playonly maindiff-noplay; do
  n=$(rows "$FC-$name")
  [[ "$n" -eq "$NSEEDS" ]] || { log "INCOMPLETE: $name has $n rows of $NSEEDS"; rc=1; }
done
n=$(rows "$FC-maindiff")
[[ "$n" -eq "$TOTAL" ]] || { log "INCOMPLETE: maindiff has $n rows of $TOTAL"; rc=1; }
log "side files written with the flags off: $(ls "$FC-proof/shard-0" | grep -c 'results.jsonl\.')"
log "report: $OUT/report.txt ($(wc -l < "$OUT/report.txt") lines)"
log "chain done rc=$rc"
[[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
exit $rc
