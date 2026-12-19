#!/usr/bin/env bash
# Build 1 of M14, interface version 5 (registry O-096, O-119): the four proof chains of one fork commit's jar, one
# after another, as the bar of 12-19 has them (docs/design/m14-running-record.md, 12-19 12:08).
#
#   bash scripts/b1_v5_proofs.sh <tag>
#
#   ctl     scripts/b1_ctl_proof.sh    the undo point, with injections at the asks the model's seat answers
#   wire    scripts/b1_wire_proof.sh   the seven arms of the wire, the fit made on the random arm's frames
#   prove   scripts/b1_prove.sh        flags off: the forkcheck on 500 seeds and the served games of iter-405
#   check   scripts/b1_check_read.sh   the payability check's corpus read, since V2Check changed
#
# STAGES names a subset. Each chain is whole on its own and reads an arm that is on disk again, so this chain can
# be launched again after a stop. It exits 3 when any chain missed its bar. Launch:
#   uv run python -m anvil.runs launch --name b1-v5-proofs-<tag> --dir data/runs/m14-b1/v5-proofs-<tag> \
#     --watch 'data/runs/cp-<tag>-*' --watch 'data/runs/wp-<tag>-*' --watch 'data/runs/ck-<tag>-*' \
#     --watch 'data/runs/sp-<tag>arm-*' --watch 'data/forkcheck/run-b1-<tag>' \
#     --launched-by '<name> [<ref>]' --stall-min 60 -- bash scripts/b1_v5_proofs.sh <tag>
set -u
TAG=${1:?usage: b1_v5_proofs.sh <tag>}
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
OUT=$REPO/data/runs/m14-b1/v5-proofs-$TAG; mkdir -p "$OUT"
export WT=${WT:-$REPO/../forge-b1c}
STAGES=${STAGES:-ctl wire prove check}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
missed=0
for stage in $STAGES; do
  case $stage in
    ctl) cmd=(bash scripts/b1_ctl_proof.sh "$TAG") ;;
    wire) cmd=(bash scripts/b1_wire_proof.sh "$TAG") ;;
    prove) cmd=(bash scripts/b1_prove.sh "$TAG") ;;
    check) cmd=(bash scripts/b1_check_read.sh "$TAG") ;;
    *) log "no stage $stage"; exit 2 ;;
  esac
  log "stage $stage starts: ${cmd[*]}"
  "${cmd[@]}" > "$OUT/$stage.log" 2>&1; rc=$?
  log "stage $stage ended rc=$rc"
  [[ $rc -eq 0 ]] || missed=$((missed + 1))
done
if [[ $missed -eq 0 ]]; then log "RESULT: every chain met its bar"; exit 0; fi
log "RESULT: $missed chain(s) missed the bar"; exit 3
