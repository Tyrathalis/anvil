#!/usr/bin/env bash
# Build 1 of M14 (m14-plan.md, "Every fork commit is proved twice"; ADR-0144, points 2 and 3): both proofs
# of one fork commit's jar.
#   1. The standing 500-seed heuristic forkcheck, compared with the pin's baseline (ADR-0025: identical
#      trace hashes, or the commit is a boundary).
#   2. The served proof: big-run/iter-405 through the old bridge, 100 games a seat, one worker on a server
#      of its own, compared game by game with the pin's jar on the same seeds (scripts/served_proof.py).
#      The pin's two runs are `rules` and `rules2` (04b0f0696d, 200 of 200 the same); SP_BASE and SP_NULL
#      name others. Against a jar older than 04b0f0696d the null is not exact and --null sets a game aside.
# The jar is data/runs/m14-b1/forge-b1-<tag>.jar (scripts/b1_build.sh). It runs in the fork worktree, which
# must be clean and hold the jar's commit's resources: a worktree at a later commit is taken when
# forge-gui/res is the same tree at both, and the run is then marked as an allowed mismatch.
# Launch: uv run python -m anvil.runs launch --name b1-prove-<tag> --dir data/runs/m14-b1/prove-<tag> \
#   --launched-by '<ListAgents name> [<ref>]' --watch 'data/forkcheck/run-b1-<tag>' --watch 'data/runs/sp-<tag>arm-*' \
#   --stall-min 60 -- bash scripts/b1_prove.sh <tag> <port>
# STAGES=forkcheck or STAGES=served runs one proof; the result line is written when both are on disk.
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"; TAG=${1:?tag}; PORT=${2:-50293}
WT=${WT:-$REPO/../forge-b1}; B1=$REPO/data/runs/m14-b1; OUT=$B1/prove-$TAG; mkdir -p "$OUT"
JAR=$B1/forge-b1-$TAG.jar; FC=$REPO/data/forkcheck/run-b1-$TAG; N=${N_GAMES:-500}; SP_BASE=${SP_BASE:-rules}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
want=$(cat "${JAR%.jar}.commit"); head=$(git -C "$WT" rev-parse HEAD)
[[ -z "$(git -C "$WT" status --porcelain)" ]] || { log "the worktree $WT is not clean"; exit 2; }
if [[ "$want" != "$head" ]]; then
  git -C "$WT" diff --quiet "$want" "$head" -- forge-gui/res || { log "forge-gui/res differs between $want and the worktree's $head"; exit 2; }
  export ANVIL_ALLOW_JAR_MISMATCH=1
  log "the worktree is at $head and the jar is $want; forge-gui/res is the same tree at both"
fi
rc=0
# STAGES names what this launch does: "forkcheck", "served", or both (the default)
STAGES=${STAGES:-forkcheck served}
if [[ " $STAGES " == *" forkcheck "* && ! -f "$FC/compare.txt" ]]; then
  log "forkcheck start jar=$JAR commit=$want"
  N_GAMES=$N SEED=20260703 JAR="$JAR" FORGE_DIR="$WT" bash scripts/forkcheck/run_forkcheck.sh "$FC" 2>&1 | tee -a "$OUT/queue.log"
  [[ -f "$FC/run.pid" ]] || { log "the forkcheck did not start"; exit 1; }
  fcpid=$(cat "$FC/run.pid")
fi
if [[ " $STAGES " == *" served "* && ! -f "$OUT/served.done" ]]; then
  log "served proof start port=$PORT"
  uv run python scripts/served_proof.py run --tag "$TAG" --jar "$JAR" --forge-dir "$WT" --port "$PORT" >> "$OUT/served.log" 2>&1 \
    || { log "the served run FAILED (see $OUT/served.log)"; rc=1; }
  [[ $rc -eq 0 ]] && touch "$OUT/served.done"
fi
if [[ -n "${fcpid:-}" ]]; then
  until [ ! -d /proc/$fcpid ]; do sleep 20; touch "$OUT/.waiting"; done
  rows=$(wc -l < "$FC/results.jsonl")
  [[ "$rows" -ge "$N" ]] || { log "forkcheck ended with $rows of $N rows"; exit 1; }
  uv run python scripts/forkcheck/compare.py "$FC" | tee "$FC/compare.txt" | tee -a "$OUT/queue.log"
fi
[[ $rc -eq 0 ]] || exit 1
[[ -f "$FC/compare.txt" && -f "$OUT/served.done" ]] || { log "stages '$STAGES' done; the other proof is not run yet"; exit 0; }
uv run python scripts/served_proof.py compare "$SP_BASE" "$TAG" --null "${SP_NULL:-rules2}" | tee "$OUT/served-compare.txt" | tee -a "$OUT/queue.log"
fc_ok=0; sp_ok=0
grep -q "main-trace hashes identical: $N/$N" "$FC/compare.txt" && fc_ok=1
# the count is named: any N of N passed before, the games the null sets aside included (an independent review, 12-19)
grep -Eq "served proof .*: ${SP_GAMES:-200}/${SP_GAMES:-200} games the same" "$OUT/served-compare.txt" && sp_ok=1
log "RESULT $TAG ($want): forkcheck $([[ $fc_ok -eq 1 ]] && echo identical || echo DIFFERS), served $([[ $sp_ok -eq 1 ]] && echo identical || echo DIFFERS)"
[[ $fc_ok -eq 1 && $sp_ok -eq 1 ]] && { echo OK > "$OUT/DONE"; exit 0; }
exit 3
