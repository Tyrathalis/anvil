#!/usr/bin/env bash
# Whether a forkcheck mainline depends on what its own copy played (registry O-100), beside
# scripts/undo_measure_chain.sh. The forkcheck plays its copy to the end before the mainline goes on. This chain
# runs the standing 500 seeds with -freshrng, under which the copy plays from another random stream and so
# plays another game, and compares every MAINLINE trace hash with the baseline's
# (data/forkcheck/run-20261215-mergefix-baseline, ADR-0142). A mainline that no copy can reach has the
# baseline's hash in every game. The jar is data/runs/undo-measure/forge-undo-measure.jar with every
# measurement flag off; FORGE_DIR stays ../forge for the reason scripts/undo_measure_chain.sh gives.
# The run's directory is not run again if it exists; move it away to rerun.
# Launch:
#   uv run python -m anvil.runs launch --name undo-freshrng-20261216 --dir data/runs/undo-measure/freshrng \
#     --watch 'data/forkcheck/run-20261216-undo4-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/undo_measure_freshrng_chain.sh
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
ROOT=$REPO/data/runs/undo-measure
OUT=$ROOT/freshrng; mkdir -p "$OUT"
JAR=$ROOT/forge-undo-measure.jar
COMMIT=$(cat "$ROOT/forge-undo-measure.commit")
FC=$REPO/data/forkcheck/run-20261216-undo4-freshrng
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start jar=$JAR ($COMMIT) sha256=$(sha256sum "$JAR" | cut -c1-16)"
if [[ -e "$FC" ]]; then log "REFUSED: $FC exists"; exit 2; fi
N_GAMES=500 SEED=20260703 JAR="$JAR" EXTRA_ARGS="-freshrng" \
  bash scripts/forkcheck/run_forkcheck.sh "$FC" >> "$OUT/queue.log" 2>&1
echo "jar_commit=$COMMIT" >> "$FC/meta.txt"
pid=$(cat "$FC/run.pid")
log "forkcheck -freshrng detached pid=$pid dir=$FC"
waited=0
while [[ -d /proc/$pid ]]; do
  n=0; [[ -f "$FC/results.jsonl" ]] && n=$(wc -l < "$FC/results.jsonl")
  echo "$(date -Iseconds) rows=$n" >> "$OUT/progress.log"
  if [[ "$n" -ge 500 ]]; then waited=$((waited + 1)); [[ $waited -gt 60 ]] && break; fi
  sleep 10
done
uv run python scripts/undo_measure_report.py --mainline "$FC" 2>&1 | tee "$OUT/report.txt" | tee -a "$OUT/queue.log"
n=$(wc -l < "$FC/results.jsonl")
rc=0; [[ "$n" -eq 500 ]] || { log "INCOMPLETE: $n rows"; rc=1; }
log "chain done rc=$rc"
[[ $rc -eq 0 ]] && echo OK > "$OUT/DONE"
exit $rc
