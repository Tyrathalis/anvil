#!/usr/bin/env bash
# The copy comparison of the undo measurement on the tip of the fork branch `undo-measure` (registry O-100),
# beside scripts/undo_measure_chain.sh, which measures the undo on the tip's parent. The tip changes only the
# copy comparison: it pairs the objects that are in their games first and marks what lies under a card object
# that is in neither game. Its jar is data/runs/undo-measure/forge-undo-measure-copydiff.jar beside its commit.
# Two reads over the standing 500 seeds (20260703 onward, heuristic seats), run together:
#   proof     one JVM, every flag off -> data/forkcheck/run-20261216-undo2-proof; every mainline and copy trace
#             hash and every status is compared with data/forkcheck/run-20261215-mergefix-baseline (ADR-0142).
#             The chain exits 1 unless all are identical.
#   copydiff  -Dforkcheck.copydiff=on, 2 JVMs of 250 seeds -> data/forkcheck/run-20261216-undo2-copydiff
# FORGE_DIR stays ../forge, the checkout at the pin, for the reason scripts/undo_measure_chain.sh gives.
# A pass whose directory exists is not run again; move it away to rerun.
# Launch:
#   uv run python -m anvil.runs launch --name undo-copydiff-20261216 --dir data/runs/undo-measure/copydiff \
#     --watch 'data/forkcheck/run-20261216-undo2-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_copydiff_chain.sh
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
ROOT=$REPO/data/runs/undo-measure
OUT=$ROOT/copydiff; mkdir -p "$OUT"
JAR=$ROOT/forge-undo-measure-copydiff.jar
COMMIT=$(cat "$ROOT/forge-undo-measure-copydiff.commit")
BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
FC=$REPO/data/forkcheck/run-20261216-undo2
SEED0=20260703; TOTAL=500
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start jar=$JAR ($COMMIT) sha256=$(sha256sum "$JAR" | cut -c1-16)"

PIDS=(); DIRS=(); COUNTS=()

start() { # name shards jvm_args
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

rows() { if [[ -f "$1/results.jsonl" ]]; then wc -l < "$1/results.jsonl"; else echo 0; fi; }

await() { # waits for every started JVM to exit; a JVM that has its rows and lingers is left after ten minutes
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

merge() { # name: the shards' files, in seed order, as one run
  local name=$1 dir=$FC-$1 sd k
  : > "$dir/results.jsonl"
  for ((k = 0; ; k++)); do
    sd=$dir/shard-$k
    [[ -d "$sd" ]] || break
    cat "$sd/results.jsonl" >> "$dir/results.jsonl"
    if [[ -f "$sd/results.jsonl.copydiff-samples.txt" ]]; then
      cat "$sd/results.jsonl.copydiff-samples.txt" >> "$dir/copydiff-samples.txt"
    fi
  done
  if ls "$dir"/shard-*/results.jsonl.undo-opaque.txt > /dev/null 2>&1; then
    awk -F'\t' '{c[$2"\t"$3] += $1} END {for (k in c) print c[k]"\t"k}' \
      "$dir"/shard-*/results.jsonl.undo-opaque.txt | sort -rn > "$dir/undo-opaque.txt"
  fi
  { cat "$dir/shard-0/meta.txt"; echo "shards=$(ls -d "$dir"/shard-* | wc -l)"; } > "$dir/meta.txt"
  uv run python scripts/forkcheck/compare.py "$dir" --baseline "$BASE" > "$dir/compare.txt" 2>&1
  log "pass $name merged: rows=$(wc -l < "$dir/results.jsonl") ($(tail -n 3 "$dir/compare.txt" | tr '\n' ' '))"
}

start proof 1 ""
start copydiff 2 "-Dforkcheck.copydiff=on"
await
merge proof
merge copydiff
uv run python scripts/undo_measure_report.py --require-identical --top 400 --proof "$FC-proof" \
  --noop /nonexistent --real /nonexistent --copydiff "$FC-copydiff" > "$OUT/report.txt" 2>&1
rc=$?
sed -n '1,8p' "$OUT/report.txt" | tee -a "$OUT/queue.log"
n=$(wc -l < "$FC-copydiff/results.jsonl")
[[ "$n" -eq $TOTAL ]] || { log "INCOMPLETE: copydiff has $n rows"; rc=1; }
log "side files written with the flags off: $(ls "$FC-proof/shard-0" | grep -c 'results.jsonl\.')"
log "report: $OUT/report.txt ($(wc -l < "$OUT/report.txt") lines)"
log "chain done rc=$rc"
[[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
exit $rc
