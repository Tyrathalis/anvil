#!/usr/bin/env bash
# The proof and the smoke of the merge's final tip (ADR-0142): the review tip (57a63a6135) plus two
# sibling crash guards and a null check in the copier (08a27b571b).
#   1. One forkcheck pass against the boundary's baseline (run-20261215-mergefix-baseline). The
#      guards are crash fixes, which the ADR-0025 exemption never covers; they are inside the
#      boundary, and the pass reads whether any of the 500 heuristic games reaches them.
#   2. The served smoke's merged-jar arm on this jar (the pin arm of merge20261215_review_chain.sh,
#      m1215revpin, is its other side: same pairs, seeds and server).
# Launch:
#   uv run python -m anvil.runs launch --name merge20261215-final --dir data/runs/merge-20261215 \
#     --watch 'data/forkcheck/run-20261215-mergefinal-*' --watch 'data/runs/m1215final*' \
#     --launched-by '<name> [<ref>]' -- bash scripts/merge20261215_final_chain.sh
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
OUT=$REPO/data/runs/merge-20261215
NEW=$OUT/forge-merge-20261215-final.jar
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }

STEM=forge-merge-20261215-final RUN=mergefinal PRIOR=data/forkcheck/run-20261215-mergefix-baseline SINGLE=1 \
  bash scripts/merge20261215_forkcheck_chain.sh || { log "FATAL: the forkcheck chain failed"; exit 4; }

log "smoke start m1215finalnew jar=$NEW"
ANVIL_EXTRA_JVM_OPTS=-Danvil.crash.trace=true uv run python scripts/final_read.py \
  --ckpt data/training/big-run/iter-405/train/last.pt --name m1215finalnew \
  --games 100 --games-per-pair 5 --seed-base 20261215 --workers 24 --port 50086 --servers 0 \
  --jar "$NEW" --skip-ante --server-args='--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3'
log "smoke done m1215finalnew rc=$?"
echo OK > "$OUT/DONE-final"
log "final chain done"
