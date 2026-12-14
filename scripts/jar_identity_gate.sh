#!/usr/bin/env bash
# Jar identity gate on the bridged path (the 08-11 obs-diff protocol, ADR-0102; ADR-0025's
# empirical exemption for a change the heuristic forkcheck cannot reach). Two same-seed
# bridged arms, one per jar, against ONE model server, then scripts/obs_diff.py window by
# window on the recorded masks and answers. A behaviour-identical change gives 0 divergent
# games. Generalises scripts/build3_memo_gate.sh (one jar, two flags) to two jars.
#
# ONE worker by default: at 8 workers the bf16 micro-batch composition flips near-tie argmax
# picks (13/120 games diverged on identical masks, 09-14), so a gate serves batches of one.
#
# Usage: jar_identity_gate.sh <out_dir> <jar_a> <jar_b> [games=32]
#   env: CKPT (default big-run/iter-405), ABIL (the merged ability table), PORT (default 50091),
#        WORKERS (1), SEED_BASE (20260914), SERVER_ARGS (default "--no-carry"), FORGE_ARGS
#        (extra harness args, e.g. "--forge-args -search ..." for a searched gate)
# Launch through anvil.runs (CLAUDE.md, long-running jobs).
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil
OUT=$1; JAR_A=$2; JAR_B=$3; GAMES=${4:-32}
PORT=${PORT:-50091}; WORKERS=${WORKERS:-1}; SEED_BASE=${SEED_BASE:-20260914}
CKPT=${CKPT:-$REPO/data/training/big-run/iter-405/train/last.pt}
ABIL=${ABIL:-$REPO/data/embeddings/abil-cf2ca6ba-m13-qwen3}
SERVER_ARGS=${SERVER_ARGS:---no-carry}
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
export PYTHONUNBUFFERED=1 DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
cd "$REPO"
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/gate.log"; }
if (echo > /dev/tcp/127.0.0.1/$PORT) 2>/dev/null; then log "port $PORT is taken; pick another PORT"; exit 3; fi
# shellcheck disable=SC2086
uv run python -m anvil.bridge.server --mode model --ckpt "$CKPT" --port "$PORT" --pass-delta 0 \
  --stats-every 0 --abilities "$ABIL" $SERVER_ARGS > "$OUT/server.log" 2>&1 &
SERVER=$!
trap 'kill -TERM $SERVER 2>/dev/null; sleep 3; kill -KILL $SERVER 2>/dev/null' EXIT
for _ in $(seq 1 300); do (echo > /dev/tcp/127.0.0.1/$PORT) 2>/dev/null && break; sleep 2; done
(echo > /dev/tcp/127.0.0.1/$PORT) 2>/dev/null || { log "server did not come up"; exit 4; }
log "server up pid=$SERVER ckpt=$CKPT args=$SERVER_ARGS"
STORES=()
for arm in a b; do
  if [ "$arm" = a ]; then JAR=$JAR_A; else JAR=$JAR_B; fi
  tag=jgate-$(basename "$OUT")-$arm
  t0=$(date +%s)
  # shellcheck disable=SC2086
  uv run python -m anvil.bridge.harness launch --pool --games "$GAMES" --games-per-pair 5 \
    --workers "$WORKERS" --bridge grpc:localhost:$PORT --census --obs --purpose "$tag" --jar "$JAR" \
    --seed-base "$SEED_BASE" --bridge-seats 0 --reask --no-yield-gpu ${FORGE_ARGS:-} > "$OUT/arm-$arm.log" 2>&1
  rc=$?
  log "arm $arm jar=$JAR sha=$(sha256sum "$JAR" | cut -c1-12) rc=$rc wall=$(( $(date +%s) - t0 ))s"
  [ $rc -eq 0 ] || exit 5
  d=$(ls -d "$REPO"/data/runs/$tag-* | tail -1)
  uv run python -m anvil.store ingest "$d" > "$OUT/ingest-$arm.log" 2>&1 || { log "ingest $arm failed"; exit 6; }
  STORES+=("$REPO/data/trajectories/$(basename "$d")")
done
uv run python scripts/obs_diff.py "${STORES[0]}" "${STORES[1]}" > "$OUT/obs-diff.txt" 2>&1
rc=$?
log "obs-diff rc=$rc: $(tail -1 "$OUT/obs-diff.txt")"
echo "rc=$rc" > "$OUT/DONE"
exit $rc
