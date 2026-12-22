#!/usr/bin/env bash
# Build 1 of M14, interface version 5 (registry O-096, O-119): the four proof chains of one fork commit's jar, one
# after another, as the bar of 12-19 has them (docs/design/m14-running-record.md, 12-19 12:08).
#
#   bash scripts/b1_v5_proofs.sh <tag>
#
#   ctl     scripts/b1_ctl_proof.sh    the undo point, with injections at the asks the model's seat answers
#   ctl-aim scripts/b1_ctl_proof.sh    the undo point again with every planned injection aimed at a cost part
#                                      of the seat's own (AT, the name its asks are filed under, which the
#                                      controller gives the proof at the part's opening), a throw and a cancel
#                                      in turn. A random seat seldom reaches one inside an action. AIM_LEAST
#                                      refusals must land after the answer to the part's ask, with a throw and
#                                      a cancel among them (interface version 6, point 13; O-192)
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
STAGES=${STAGES:-ctl ctl-aim wire prove check}
AIM_AT=${AIM_AT:-getCostDecisionMaker}; AIM_LEAST=${AIM_LEAST:-50}
B1=$REPO/data/runs/m14-b1
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
missed=0
for stage in $STAGES; do
  case $stage in
    ctl) cmd=(bash scripts/b1_ctl_proof.sh "$TAG") ;;
    ctl-aim) cmd=(env AT="$AIM_AT" LEAST="$AIM_LEAST" OUT="$B1/ctl-proof-$TAG-aim" JAR="$B1/forge-b1-$TAG.jar"
                  bash scripts/b1_ctl_proof.sh "$TAG-aim") ;;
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
