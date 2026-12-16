#!/usr/bin/env bash
# The undo measurement in the forkcheck (registry O-095 and O-100): the proof that the measurement's flags are
# inert when off, and the measurement itself, on the standing 500 seeds (20260703 onward, heuristic seats).
# The jar is the fork branch `undo-measure` (worktree ../forge-undo), copied to
# data/runs/undo-measure/forge-undo-measure.jar beside its commit. The findings are
# docs/ops/undo-measurement-2026-12-16.md.
#
#   proof    one JVM, every flag off, 500 seeds -> data/forkcheck/run-20261216-undo-proof; every mainline and
#            copy trace hash and every status is compared with the pin's baseline
#            data/forkcheck/run-20261215-mergefix-baseline (ADR-0142). The chain exits 1 unless all are identical.
#   measure  three passes, each over the same 500 seeds:
#              real      -Dforkcheck.undo.real=5   a played step rolled back, in a copy, at every 5th priority ask
#              copydiff  -Dforkcheck.copydiff=on   the forkcheck's copy against its mainline, field by field
#              noop      -Dforkcheck.undo=on       a mark and a restore at every priority ask of the mainline
#            real (5 JVMs of 100 seeds) and copydiff (1 JVM) run together; noop (5 JVMs of 100 seeds) runs after
#            them with nothing beside it, since its times are read. A game does not depend on the games its JVM
#            played before (each pass is compared with the baseline's hashes, which one JVM made).
#
# FORGE_DIR stays ../forge, the checkout at the pin, and not the jar's own worktree: the trace hashes depend on
# the directory the JVM runs in (the same jar reproduces the baseline from ../forge/forge-gui and not from a new
# worktree whose files are identical), and the two checkouts' forge-gui trees do not differ.
#
# A pass whose directory exists is not run again (results.jsonl is appended to); move it away to rerun.
# Launch:
#   uv run python -m anvil.runs launch --name undo-proof-20261216 --dir data/runs/undo-measure/proof \
#     --watch 'data/forkcheck/run-20261216-undo-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_chain.sh proof
#   uv run python -m anvil.runs launch --name undo-measure-20261216 --dir data/runs/undo-measure/measure \
#     --watch 'data/forkcheck/run-20261216-undo-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_chain.sh measure
set -u
MODE=${1:?usage: undo_measure_chain.sh proof|measure}
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
ROOT=$REPO/data/runs/undo-measure
OUT=${OUT:-$ROOT/$MODE}; mkdir -p "$OUT"   # OUT, FC and TOTAL are overridden only by a dry run of this script
JAR=$ROOT/forge-undo-measure.jar
COMMIT=$(cat "$ROOT/forge-undo-measure.commit")
BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
FC=${FC:-$REPO/data/forkcheck/run-20261216-undo}
SEED0=20260703; TOTAL=${TOTAL:-500}
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start mode=$MODE jar=$JAR ($COMMIT) sha256=$(sha256sum "$JAR" | cut -c1-16)"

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
  local name=$1 dir=$FC-$1 sd first=1 k
  : > "$dir/results.jsonl"
  for ((k = 0; ; k++)); do
    sd=$dir/shard-$k
    [[ -d "$sd" ]] || break
    cat "$sd/results.jsonl" >> "$dir/results.jsonl"
    if [[ -f "$sd/results.jsonl.undo-moments.csv" ]]; then
      if [[ $first -eq 1 ]]; then cat "$sd/results.jsonl.undo-moments.csv" > "$dir/undo-moments.csv"
      else tail -n +2 "$sd/results.jsonl.undo-moments.csv" >> "$dir/undo-moments.csv"; fi
    fi
    if [[ -f "$sd/results.jsonl.copydiff-samples.txt" ]]; then
      cat "$sd/results.jsonl.copydiff-samples.txt" >> "$dir/copydiff-samples.txt"
    fi
    first=0
  done
  if ls "$dir"/shard-*/results.jsonl.undo-opaque.txt > /dev/null 2>&1; then
    awk -F'\t' '{c[$2"\t"$3] += $1} END {for (k in c) print c[k]"\t"k}' \
      "$dir"/shard-*/results.jsonl.undo-opaque.txt | sort -rn > "$dir/undo-opaque.txt"
  fi
  { cat "$dir/shard-0/meta.txt"; echo "shards=$(ls -d "$dir"/shard-* | wc -l)"; } > "$dir/meta.txt"
  uv run python scripts/forkcheck/compare.py "$dir" --baseline "$BASE" > "$dir/compare.txt" 2>&1
  log "pass $name merged: rows=$(wc -l < "$dir/results.jsonl") ($(tail -n 3 "$dir/compare.txt" | tr '\n' ' '))"
}

case "$MODE" in
  proof)
    start proof 1 ""
    await
    merge proof
    uv run python scripts/undo_measure_report.py --require-identical --proof "$FC-proof" --noop /nonexistent \
      --real /nonexistent --copydiff /nonexistent > "$OUT/report.txt" 2>&1
    rc=$?
    cat "$OUT/report.txt" | tee -a "$OUT/queue.log"
    extra=$(ls "$FC-proof/shard-0" | grep -c 'results.jsonl\.')
    log "side files written with the flags off: $extra"
    log "chain done rc=$rc"
    [[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
    exit $rc
    ;;
  measure)
    start real 5 "-Dforkcheck.undo.real=5"
    start copydiff 1 "-Dforkcheck.copydiff=on"
    await
    merge real
    merge copydiff
    start noop 5 "-Dforkcheck.undo=on"
    await
    merge noop
    uv run python scripts/undo_measure_report.py --top 400 --proof "$FC-proof" --noop "$FC-noop" \
      --real "$FC-real" --copydiff "$FC-copydiff" > "$OUT/report.txt" 2>&1
    rc=0
    for name in real copydiff noop; do
      n=$(wc -l < "$FC-$name/results.jsonl")
      [[ "$n" -eq $TOTAL ]] || { log "INCOMPLETE: $name has $n rows"; rc=1; }
    done
    log "report: $OUT/report.txt ($(wc -l < "$OUT/report.txt") lines)"
    log "chain done rc=$rc"
    [[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
    exit $rc
    ;;
  *) echo "unknown mode $MODE" >&2; exit 2 ;;
esac
