#!/usr/bin/env bash
# The fork branch audit-stage-a-split's cheap proofs (m13-plan.md, "At search off's close", step 3):
#   1. the standing 500-seed heuristic forkcheck on the candidate jar, compared with the era's baseline
#      (ADR-0025: identical trace hashes, or the change is a boundary for heuristic games);
#   2. the 96 Monte Carlo games on the pin's jar and on the candidate's, same seeds (expected to differ:
#      the bridge isolation is a boundary for that opponent).
# Launch: uv run python -m anvil.runs launch --name m13-pin-a-proof --dir data/runs/m13-pin-a \
#   --launched-by '<ListAgents name> [<ref>]' --watch 'data/forkcheck/run-20261130-pin-a' --watch 'data/runs/pa-mc*' \
#   --stall-min 60 -- bash scripts/m13_pin_a_proof.sh
set -u
REPO=${REPO:-$(cd "$(dirname "$0")/.." && pwd)}; cd "$REPO"
OUT=$REPO/data/runs/m13-pin-a; mkdir -p "$OUT"
JAR=${JAR:-$OUT/forge-audit-a.jar}; MC=${MC:-pa-mc}
PIN_JAR=${PIN_JAR:-$REPO/data/runs/m13-build2/forge-b2-mcguard.jar}
FC=${FC:-$REPO/data/forkcheck/run-20261130-pin-a}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 1; }
if [[ ! -f "$FC/compare.txt" ]]; then
  log "forkcheck start jar=$JAR ($(cat "${JAR%.jar}.commit" 2>/dev/null))"
  N_GAMES=500 SEED=20260703 JAR="$JAR" FORGE_DIR="${FORGE_DIR:-$REPO/../forge-audit-split}" \
    bash scripts/forkcheck/run_forkcheck.sh "$FC" | tee -a "$OUT/queue.log"
  pid=$(cat "$FC/run.pid")
  until [ ! -d /proc/$pid ] || { [ -f "$FC/results.jsonl" ] && [ "$(wc -l < "$FC/results.jsonl")" -ge 500 ]; }; do
    sleep 60; touch "$OUT/.waiting"
  done
  uv run python scripts/forkcheck/compare.py "$FC" | tee "$FC/compare.txt" | tee -a "$OUT/queue.log"
fi
if [[ ! -f data/runs/$MC-pair.json ]]; then
  log "mcjar: the pin's jar against the candidate, 96 Monte Carlo games"
  uv run python scripts/m13_queue_pair.py mcjar --name "$MC" --games 96 --workers 24 --seed-base 20261123 \
    --jar "$PIN_JAR" --jar-b "$JAR" 2>&1 | tee -a "$OUT/queue.log" || { log "mcjar FAILED"; exit 1; }
fi
log "done"; echo OK > "$OUT/DONE"
