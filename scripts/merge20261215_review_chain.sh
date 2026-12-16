#!/usr/bin/env bash
# The reads that follow the independent review of the 12-15 upstream merge (ADR-0142): three fork
# commits on the diagnostics tip (the census wrapper's reveal before a served discard, the copier's
# departed-player test, the forkcheck's guarded tally).
#   1. An ADR-0025 identity proof of the new tip against the boundary's baseline
#      (run-20261215-mergefix-baseline): heuristic seats, 500 seeds, one pass.
#   2. The served smoke again, each jar on its own engine's card scripts. The first smoke ran the
#      pin's jar in the merged checkout, so its pin arm read the merged scripts; here the pin arm runs
#      with FORGE_DIR on a worktree at the pin (../forge-optid, a56adb3c27).
# Launch:
#   uv run python -m anvil.runs launch --name merge20261215-review --dir data/runs/merge-20261215 \
#     --watch 'data/forkcheck/run-20261215-mergerev-*' --watch 'data/runs/m1215rev*' \
#     --launched-by '<name> [<ref>]' -- bash scripts/merge20261215_review_chain.sh
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
OUT=$REPO/data/runs/merge-20261215
PIN=$REPO/data/runs/optid-proof-20261213/forge-optid-a56adb3c27.jar
PINDIR=/home/tyrathalis/Everything/Projects/forge-optid
NEW=$OUT/forge-merge-20261215-rev.jar
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }

[[ "$(git -C "$PINDIR" rev-parse --short=10 HEAD)" == a56adb3c27 ]] || { log "FATAL: $PINDIR is not at the pin"; exit 3; }
[[ -z "$(git -C "$PINDIR" status --porcelain)" ]] || { log "FATAL: $PINDIR is dirty"; exit 3; }

STEM=forge-merge-20261215-rev RUN=mergerev PRIOR=data/forkcheck/run-20261215-mergefix-baseline SINGLE=1 \
  bash scripts/merge20261215_forkcheck_chain.sh || { log "FATAL: the forkcheck chain failed"; exit 4; }

smoke() { # name jar forge-dir
  log "smoke start $1 jar=$2 forge_dir=$3"
  FORGE_DIR="$3" ANVIL_EXTRA_JVM_OPTS=-Danvil.crash.trace=true uv run python scripts/final_read.py \
    --ckpt data/training/big-run/iter-405/train/last.pt --name "$1" \
    --games 100 --games-per-pair 5 --seed-base 20261215 --workers 24 --port 50086 --servers 0 \
    --jar "$2" --skip-ante --server-args='--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3'
  log "smoke done $1 rc=$?"
}

smoke m1215revpin "$PIN" "$PINDIR"
smoke m1215revnew "$NEW" /home/tyrathalis/Everything/Projects/forge
echo OK > "$OUT/DONE-review"
log "review chain done"
