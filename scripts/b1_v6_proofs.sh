#!/usr/bin/env bash
# Build 1 of M14, interface version 6: the proof chain of one fork commit's jar, on the bar of
# docs/design/v2-interface.md ("Interface version 6", The bar) and of registry O-201 for the audit.
#
#   bash scripts/b1_v6_proofs.sh <tag>
#
# The fork's tests run first and alone. The rest runs in two streams side by side, each a list of stages in order:
#
#   tests    scripts/b1_fork_tests.sh   every fork test of v2: the closure, the bounds' boards, changed
#                                       characteristics, face-down cards, the loop cap, the new asks
#   prove    scripts/b1_prove.sh        flags off: the forkcheck on 500 seeds and the served games of iter-405
#   wire     scripts/b1_wire_proof.sh   the seven arms of the wire; no callback may be the heuristic's on v2's seat
#   v5check  scripts/v2_v5_check.py     version 5's frozen checker on the frames of the arms `random` and `served-a`
#   served-audit  the audit on v2's seat served by the network `wire` fitted (its `fit`): 48 games, every eighth ask
#                 judged and every closure made after a refusal
#   ctl      scripts/b1_ctl_proof.sh    the undo point, with injections by depth
#   ctl-aim  scripts/b1_ctl_proof.sh    the undo point, with every injection aimed at a cost part's asks (point 13)
#   audit    scripts/b1_check_read.sh   200 games of 200 pairs: every second ask judged, with the cuts inside an action
#                                       and the closures made after a refusal (O-201)
#   check    scripts/b1_check_read.sh   the other five arms: play, play-off, rec, rec-off and rec-nowriter
#   facedown the swap on games of the precon pool that play cards face down (pc-033 and pc-117), read against the
#            precon pool's tables; it fails where no card was face down
#
# STREAM_A and STREAM_B name the stages of each stream. Each stage is whole on its own; an arm that is on disk is read
# again, but for ctl and ctl-aim, whose directories are moved away to play them again. WORKERS is a stream's games at a
# time: twelve took 28 GB, so two streams take eight each. The served games of `prove` and the fit of `wire` both use
# the GPU and stay in one stream. It exits 3 when a stage missed its bar. Launch:
#   uv run python -m anvil.runs launch --name b1-v6-proofs-<tag> --dir data/runs/m14-b1/v6-proofs-<tag> \
#     --watch 'data/runs/cp-<tag>-*' --watch 'data/runs/wp-<tag>-*' --watch 'data/runs/ck-<tag>-*' \
#     --watch 'data/runs/sa-<tag>-*' --watch 'data/runs/fd-<tag>-*' --watch 'data/runs/sp-<tag>arm-*' --watch 'data/forkcheck/run-b1-<tag>' \
#     --launched-by '<name> [<ref>]' --stall-min 60 -- bash scripts/b1_v6_proofs.sh <tag>
set -u
TAG=${1:?usage: b1_v6_proofs.sh <tag>}
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
B1=$REPO/data/runs/m14-b1; OUT=$B1/v6-proofs-$TAG; mkdir -p "$OUT"
export WT; WT=$(cd "${WT:-$REPO/../forge-b1c}" && pwd)
export WORKERS=${WORKERS:-8} CHECK_JOBS=${CHECK_JOBS:-4}
STREAM_A=${STREAM_A-prove wire v5check served-audit ctl-aim facedown}
STREAM_B=${STREAM_B-audit ctl check}
TESTS=${TESTS:-1}; AUDIT_GAMES=${AUDIT_GAMES:-48}; AIM_AT=${AIM_AT:-getCostDecisionMaker}; AIM_LEAST=${AIM_LEAST:-50}
V5=${V5:-$REPO/../anvil-v5check}     # a checkout of 8017bd2 with the data directory's tables linked in
JAR=$B1/forge-b1-$TAG.jar
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
[[ "$(cat "${JAR%.jar}.commit")" == "$(git -C "$WT" rev-parse HEAD)" && -z "$(git -C "$WT" status --porcelain)" ]] \
  || { log "the worktree $WT is not the jar's commit, clean"; exit 2; }
rm -f "$OUT"/missed.*

latest() { ls -dt "$REPO"/data/runs/$1-2* 2>/dev/null | head -1; }
v5check() {
  local rc=0 a
  for a in random served-a; do
    uv run python scripts/v2_v5_check.py "$(latest "wp-$TAG-$a")" --checkout "$V5" --jobs "$CHECK_JOBS" \
      > "$OUT/v5check-$a.txt" 2>&1 || rc=1
    echo "$a: $(tail -n 1 "$OUT/v5check-$a.txt")"
  done
  return $rc
}
facedown() {
  local run; run=$(latest "fd-$TAG")
  if [[ -z "$run" || ! -f "$run/summary.json" ]]; then
    FORGE_DIR=$WT DISPLAY=${DISPLAY:-:0} ANVIL_EXTRA_JVM_OPTS="-Danvil.v2.audit.clock=36000" \
      uv run python -m anvil.bridge.harness launch --pairs-file scripts/b1_facedown_pairs.txt --games 24 \
        --games-per-pair 24 --workers "$WORKERS" --bridge local-random --bridge-seats 0 --no-tape --purpose "fd-$TAG" \
        --pool-version 869c95f1 --seed-base 20261216 --jar "$JAR" \
        --forge-args "-v2frame beside-results -v2seat random" || return 1
    run=$(latest "fd-$TAG")
  fi
  uv run python scripts/v2_frame_check.py "$run" --jobs "$CHECK_JOBS" --cards data/embeddings/869c95f1-qwen3 \
    --abilities data/embeddings/abil-precon-m14-qwen3 > "$OUT/facedown-check.txt" 2>&1 || { tail "$OUT/facedown-check.txt"; return 1; }
  grep -E '^games 24;' "$OUT/facedown-check.txt" || { echo "not 24 games"; return 1; }
  grep -E '^ +[0-9.]+  face_key$' "$OUT/facedown-check.txt" || { echo "no key of a face-down card was written"; return 1; }
}
served_audit() {
  local run port=${AUDIT_PORT:-50177} pid rc=0; run=$(latest "sa-$TAG")
  if [[ -z "$run" || ! -f "$run/summary.json" ]]; then
    uv run python scripts/v2_serve.py --port "$port" --counters "$OUT/served-audit.counters.json" \
      --state "$B1/wire-proof-$TAG/fit/iter-0001" --alone --sample --salt 1 > "$OUT/served-audit.server.log" 2>&1 &
    for _ in $(seq 1 120); do grep -q "^v2 server on" "$OUT/served-audit.server.log" && break; sleep 1; done
    pid=$(ss -ltnpH "sport = :$port" | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -1)
    [[ -n "$pid" ]] || { tail -n 5 "$OUT/served-audit.server.log"; return 1; }
    FORGE_DIR=$WT DISPLAY=${DISPLAY:-:0} \
      ANVIL_EXTRA_JVM_OPTS="-Danvil.v2.check.audit=8 -Danvil.v2.check.audit.max=256 -Danvil.v2.audit.clock=36000" \
      uv run python -m anvil.bridge.harness launch \
        --pairs-file "$REPO/data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt" --games "$AUDIT_GAMES" --games-per-pair 1 \
        --workers "$WORKERS" --bridge local-random --bridge-seats 0 --no-tape --purpose "sa-$TAG" --pool-version cf2ca6ba \
        --seed-base 20261216 --jar "$JAR" \
        --forge-args "-v2frame beside-results -v2seat wire:127.0.0.1:$port -v2ckpt fit-iter-0001" || rc=1
    kill -TERM "$pid"
    [[ $rc -eq 0 ]] || return 1
    run=$(latest "sa-$TAG")
  fi
  grep -h "\[v2-check\]" "$run"/workers/*/out.log > "$OUT/served-audit.faults.txt"
  uv run python scripts/b1_check_read.py sum "$run" --require --games "$AUDIT_GAMES" --judged
}
stage() { # one stage by its name
  case $1 in
    tests) bash scripts/b1_fork_tests.sh "$OUT/tests" ;;
    prove) bash scripts/b1_prove.sh "$TAG" ;;
    wire) STOCK_ALLOWED=none bash scripts/b1_wire_proof.sh "$TAG" ;;      # no callback is named none: none is allowed
    v5check) v5check ;;
    served-audit) served_audit ;;
    ctl) bash scripts/b1_ctl_proof.sh "$TAG" ;;
    ctl-aim) AT=$AIM_AT LEAST=$AIM_LEAST OUT=$B1/ctl-proof-$TAG-aim JAR=$JAR bash scripts/b1_ctl_proof.sh "$TAG-aim" ;;
    audit) GPP=1 ARMS=audit AUDIT=2 AUDIT_OPTS="-Danvil.v2.check.audit.max=256" OUT=$B1/check-$TAG-deep \
             bash scripts/b1_check_read.sh "$TAG" 200 ;;
    check) ARMS="play play-off rec rec-off rec-nowriter" bash scripts/b1_check_read.sh "$TAG" ;;
    facedown) facedown ;;
    *) echo "no stage $1"; return 2 ;;
  esac
}
run() { # a stream: its name, then its stages
  local name=$1 s rc; shift
  for s in "$@"; do
    log "[$name] stage $s starts"
    stage "$s" > "$OUT/$s.log" 2>&1; rc=$?
    log "[$name] stage $s ended rc=$rc"
    [[ $rc -eq 0 ]] || echo "$rc" > "$OUT/missed.$s"
  done
}
if [[ $TESTS == 1 ]]; then
  run first tests
  [[ ! -e "$OUT/missed.tests" ]] || { log "RESULT: the fork's tests do not pass, so nothing was played"; exit 3; }
fi
run A $STREAM_A & run B $STREAM_B & wait
missed=$(cd "$OUT" && ls missed.* 2>/dev/null | sed 's/missed\.//' | tr '\n' ' ')
[[ -z "$missed" ]] && { log "RESULT: every stage met its bar"; exit 0; }
log "RESULT: these stages missed the bar: $missed"; exit 3
