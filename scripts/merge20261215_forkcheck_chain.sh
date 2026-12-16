#!/usr/bin/env bash
# The forkcheck of the upstream merge that sets up v2 (registry O-074; the merge's ADR is written from
# this read, after ADR-0128's pattern). Heuristic seats, Monte Carlo off, the standing 500 seeds.
# Identity with the old jar is not expected. Three reads:
#   1. the new baseline run-20261215-merge-baseline: crashes, and the copy-fidelity mix against the
#      pin's 467 / 33 / 0;
#   2. its drift against the pin's proof run (for the record only, never a proof);
#   3. a second pass on the same jar and seeds (run-20261215-merge-repeat) against the new baseline:
#      whether the baseline reproduces, since every later tip is proven against it.
# A fixed jar reruns the chain with STEM=<jar stem> RUN=<name> PRIOR=<run dir to compare with>.
# The placer fix (fork e654441e91) ran it as
#   STEM=forge-merge-20261215-fix RUN=mergefix PRIOR=data/forkcheck/run-20261215-merge-baseline
# so its baseline is compared with the unfixed merge's (how many games the fix changes).
# SINGLE=1 runs the first pass only (an ADR-0025 identity proof of a later tip against PRIOR).
# Launch:
#   uv run python -m anvil.runs launch --name merge20261215-forkcheck --dir data/runs/merge-20261215 \
#     --watch 'data/forkcheck/run-20261215-merge-*' --launched-by '<name> [<ref>]' \
#     -- bash scripts/merge20261215_forkcheck_chain.sh
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
OUT=$REPO/data/runs/merge-20261215; mkdir -p "$OUT"
STEM=${STEM:-forge-merge-20261215}; RUN=${RUN:-merge}
JAR=$OUT/$STEM.jar
OLD=$REPO/${PRIOR:-data/forkcheck/run-20261213-optid-a56adb3c27}
BASE=$REPO/data/forkcheck/run-20261215-$RUN-baseline
REP=$REPO/data/forkcheck/run-20261215-$RUN-repeat
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
log "chain start jar=$JAR ($(cat "$OUT/$STEM.commit"))"

pass() { # dir baseline
  local fc=$1 base=$2
  if [[ ! -f "$fc/compare.txt" ]]; then
    N_GAMES=500 SEED=20260703 JAR="$JAR" bash scripts/forkcheck/run_forkcheck.sh "$fc" | tee -a "$OUT/queue.log"
    local pid; pid=$(cat "$fc/run.pid")
    log "forkcheck detached pid=$pid dir=$fc"
    until [ ! -d /proc/$pid ] || { [ -f "$fc/results.jsonl" ] && [ "$(wc -l < "$fc/results.jsonl")" -ge 500 ]; }; do sleep 30; done
    sleep 5
    uv run python scripts/forkcheck/compare.py "$fc" --baseline "$base" | tee "$fc/compare.txt" | tee -a "$OUT/queue.log"
  fi
  log "pass done $fc rows=$(wc -l < "$fc/results.jsonl")"
}

pass "$BASE" "$OLD"
[[ "${SINGLE:-0}" == "1" ]] || pass "$REP" "$BASE"
echo OK > "$OUT/DONE-$RUN"
log "chain done"
