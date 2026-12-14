#!/usr/bin/env bash
# The lookahead pilot's Phase 0 (docs/design/v2-lookahead-pilot.md, "Phase 0"), end to end on the
# 12-05 read's games: steps 1 and 2 (the label audit and the join, the dose table as a check) by
# scripts/lookahead_phase0.py, then step 3, a disposable fit at each dose (T = 0.05 and 0.025)
# beside a placebo fit (the same tilt with the values permuted within S), every checkpoint read
# on the development pass, and each dose compared with its placebo by matchup.
#
# Usage: lookahead_phase0_run.sh <out_dir>
#   env: LR (default 1e-5, the middle of the fit's grid), STEPS (1500, about one pass over the
#        tilted windows), SAVE_EVERY (500), DOSES ("0.05 0.025"), PLACEBO_SEED (1)
# Launch through anvil.runs (CLAUDE.md, long-running jobs). About two GPU hours at the defaults.
set -euo pipefail
REPO=/home/tyrathalis/Everything/Projects/Anvil
OUT=$1; mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
LR=${LR:-1e-5}; STEPS=${STEPS:-1500}; SAVE_EVERY=${SAVE_EVERY:-500}
DOSES=${DOSES:-"0.05 0.025"}; PLACEBO_SEED=${PLACEBO_SEED:-1}
D=$REPO/data
RUNS=$D/runs/la405pinarm-s0-20261205-203953,$D/runs/la405pinarm-s1-20261205-203953
TEACHER=$D/training/big-run/iter-405/train/last.pt
ABIL=$D/embeddings/abil-cf2ca6ba-m13-qwen3
cd "$REPO"
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/phase0.log"; }
log "phase0 start lr=$LR steps=$STEPS save_every=$SAVE_EVERY doses=[$DOSES] placebo_seed=$PLACEBO_SEED commit=$(git rev-parse --short HEAD)"

# Steps 1 and 2.
uv run python scripts/lookahead_phase0.py --runs ${RUNS//,/ } --teacher "$TEACHER" --abilities "$ABIL" \
  --out "$OUT/steps12" > "$OUT/steps12.log" 2>&1
log "steps 1-2 done -> $OUT/steps12/phase0.json"

COMMON=(--teacher "$TEACHER" --abilities "$ABIL" --runs "$RUNS" --anchor-root "$D/trajectories")
# Step 3: the fits.
for T in $DOSES; do
  for kind in dose placebo; do
    name=$kind-T$T
    extra=()
    [ "$kind" = placebo ] && extra=(--placebo-seed "$PLACEBO_SEED")
    t0=$(date +%s)
    uv run python -m anvil.training.lookahead_distill "${COMMON[@]}" --out "$OUT/fit-$name" --temperature "$T" \
      --lr "$LR" --steps "$STEPS" --save-every "$SAVE_EVERY" "${extra[@]}" > "$OUT/fit-$name.log" 2>&1
    log "fit $name done in $(( $(date +%s) - t0 ))s"
  done
done
# Every checkpoint read on the development pass, step zero (the teacher) included.
for T in $DOSES; do
  for kind in dose placebo; do
    name=$kind-T$T
    for ck in "$OUT/fit-$name"/step-*.pt; do
      step=$(basename "$ck" .pt); step=${step#step-}
      ev="$OUT/fit-$name/eval-$step.json"
      uv run python -m anvil.training.lookahead_distill "${COMMON[@]}" --out "$OUT/fit-$name" \
        --eval-only "$ck" --eval-out "$ev" > "$OUT/eval-$name-$step.log" 2>&1
      log "eval $name step $step: $(grep -m1 '^\[lookahead\] [0-9]' "$OUT/eval-$name-$step.log" | cut -c1-160)"
    done
  done
done
# Each dose against its placebo.
for T in $DOSES; do
  uv run python -m anvil.training.lookahead_distill compare "$OUT/fit-dose-T$T" "$OUT/fit-placebo-T$T" \
    --json "$OUT/compare-T$T.json" > "$OUT/compare-T$T.log" 2>&1
  log "compare T=$T -> $OUT/compare-T$T.log"
done
log "phase0 done"
