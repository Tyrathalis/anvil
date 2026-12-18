#!/usr/bin/env bash
# Build 1 of M14, step 4 (registry O-095): the proof of the fork's undo of an action, in the mainline of the
# standing 500 forkcheck seeds (20260703 onward, heuristic seats).
#
#   bash scripts/b1_undo_chain.sh <tag> [pass ...]      a pass is N or pN; the default is "5 1 p1"
#
# The jar is data/runs/m14-b1/forge-b1-<tag>.jar (scripts/b1_build.sh). Each pass plays the same 500 seeds in
# SHARDS JVMs (default 10, of 50 seeds). A pass N runs -Dforkcheck.undo.main=N: it marks the mainline at every
# Nth priority ask that no step is in flight at, plays a step of one to three priority asks, undoes it with
# AnvilUndo, compares the whole state with the mark's, and plays the step again. With N=1 each step of each game
# is played, undone and played again. A pass pN adds -Dforkcheck.undo.main.perturb=on: the step that is undone
# plays from another random stream, so the play after the undo is not the play that was undone and cannot
# write the same values over a residue. The passes run one after the other.
#
# The bar (scripts/b1_undo_report.py --require --games 500): no difference after any undo, every replay reaches
# the state the undone play reached, and every mainline hash, copy hash and status is the baseline's
# (data/forkcheck/run-20261215-mergefix-baseline, ADR-0142). For a perturbed pass the replay and the copy are
# not compared, and a game that ended inside a perturbed step is set aside and counted. The chain exits 3 when a
# pass misses the bar.
#
# A game does not depend on the games its JVM played before: each pass is compared with the baseline's hashes,
# which one JVM made. A pass whose directory exists is refused; move it away to rerun.
# Launch:
#   uv run python -m anvil.runs launch --name b1-undo-<tag> --dir data/runs/m14-b1/undo-<tag> \
#     --watch 'data/forkcheck/run-b1-undo-<tag>-*' --launched-by '<name> [<ref>]' --stall-min 60 \
#     -- bash scripts/b1_undo_chain.sh <tag>
set -u
TAG=${1:?usage: b1_undo_chain.sh <tag> [pass ...]}; shift
EVERY=("$@"); [[ ${#EVERY[@]} -gt 0 ]] || EVERY=(5 1 p1)
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
WT=${WT:-$REPO/../forge-b1}; B1=$REPO/data/runs/m14-b1
OUT=${OUT:-$B1/undo-$TAG}; mkdir -p "$OUT"   # OUT, FC, TOTAL and SHARDS are overridden only by a dry run
JAR=$B1/forge-b1-$TAG.jar
BASE=$REPO/data/forkcheck/run-20261215-mergefix-baseline
FC=${FC:-$REPO/data/forkcheck/run-b1-undo-$TAG}
SEED0=20260703; TOTAL=${TOTAL:-500}; SHARDS=${SHARDS:-10}
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
want=$(cat "${JAR%.jar}.commit"); head=$(git -C "$WT" rev-parse HEAD)
[[ -z "$(git -C "$WT" status --porcelain)" ]] || { log "the worktree $WT is not clean"; exit 2; }
if [[ "$want" != "$head" ]]; then
  git -C "$WT" diff --quiet "$want" "$head" -- forge-gui/res || { log "forge-gui/res differs between $want and the worktree's $head"; exit 2; }
  export ANVIL_ALLOW_JAR_MISMATCH=1
  log "the worktree is at $head and the jar is $want; forge-gui/res is the same tree at both"
fi
log "chain start tag=$TAG jar=$JAR ($want) sha256=$(sha256sum "$JAR" | cut -c1-16) every='${EVERY[*]}' shards=$SHARDS"

rows() { if [[ -f "$1/results.jsonl" ]]; then wc -l < "$1/results.jsonl"; else echo 0; fi; }

pass() { # N or pN: start the shards, wait for them, merge, read
  local every=${1#p} dir=$FC-main$1 per=$((TOTAL / SHARDS)) k working lingering line waited=0
  local pids=() dirs=() jvm="-Dforkcheck.undo.main=${1#p}"
  [[ $1 == p* ]] && jvm+=" -Dforkcheck.undo.main.perturb=on"
  every=$1
  if [[ -e "$dir" ]]; then log "REFUSED: $dir exists"; return 2; fi
  mkdir -p "$dir"
  for ((k = 0; k < SHARDS; k++)); do
    N_GAMES=$per SEED=$((SEED0 + k * per)) JAR="$JAR" FORGE_DIR="$WT" JVM_ARGS="$jvm" \
      bash scripts/forkcheck/run_forkcheck.sh "$dir/shard-$k" >> "$OUT/queue.log" 2>&1
    [[ -f "$dir/shard-$k/run.pid" ]] || { log "shard $k of main$every did not start"; return 1; }
    pids+=("$(cat "$dir/shard-$k/run.pid")"); dirs+=("$dir/shard-$k")
  done
  log "pass main$every started: $SHARDS JVMs of $per seeds"
  while :; do   # a JVM that has its rows and lingers is left after ten minutes
    working=0; lingering=0; line=""
    for k in "${!pids[@]}"; do
      line+=" $k=$(rows "${dirs[$k]}")"
      if [[ -d /proc/${pids[$k]} ]]; then
        if [[ "$(rows "${dirs[$k]}")" -lt "$per" ]]; then working=$((working + 1)); else lingering=$((lingering + 1)); fi
      fi
    done
    echo "$(date -Iseconds) main$every$line" >> "$OUT/progress.log"
    if [[ $working -eq 0 ]]; then
      if [[ $lingering -eq 0 ]]; then break; fi
      waited=$((waited + 1))
      if [[ $waited -gt 60 ]]; then log "WARNING: $lingering JVMs have their rows and have not exited"; break; fi
    fi
    sleep 10
  done
  : > "$dir/results.jsonl"
  local first=1 f
  for ((k = 0; k < SHARDS; k++)); do
    cat "$dir/shard-$k/results.jsonl" >> "$dir/results.jsonl"
    f=$dir/shard-$k/results.jsonl.undo-moments.csv
    if [[ -f "$f" ]]; then
      if [[ $first -eq 1 ]]; then cat "$f" > "$dir/undo-moments.csv"; else tail -n +2 "$f" >> "$dir/undo-moments.csv"; fi
      first=0
    fi
  done
  if ls "$dir"/shard-*/results.jsonl.undo-opaque.txt > /dev/null 2>&1; then
    awk -F'\t' '{c[$2"\t"$3] += $1} END {for (k in c) print c[k]"\t"k}' \
      "$dir"/shard-*/results.jsonl.undo-opaque.txt | sort -rn > "$dir/undo-opaque.txt"
  fi
  grep -h 'anvil-undo' "$dir"/shard-*/run.log | cut -c1-300 | sort | uniq -c | sort -rn > "$dir/undo-problems.txt"
  { cat "$dir/shard-0/meta.txt"; echo "shards=$SHARDS"; } > "$dir/meta.txt"
  local n; n=$(rows "$dir")
  [[ "$n" -eq "$TOTAL" ]] || { log "INCOMPLETE: main$every has $n of $TOTAL rows"; return 1; }
  uv run python scripts/b1_undo_report.py "$dir" --baseline "$BASE" --require --games "$TOTAL" > "$OUT/report-main$every.txt" 2>&1
  local rc=$?
  log "pass main$every read rc=$rc: $(tail -n 1 "$OUT/report-main$every.txt")"
  return $rc
}

rc=0
for e in "${EVERY[@]}"; do
  pass "$e" || rc=$?
done
log "chain done rc=$rc"
[[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
exit $rc
