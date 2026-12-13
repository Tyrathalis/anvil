#!/usr/bin/env bash
# THE SCORER PILOT'S TEACHER GAMES (docs/design/v2-scorer-pilot.md; registry O-071).
# big-run/iter-405 on the pin's jar, sampled at temperature 1, on one seed stream: SELF stores of self-play, then
# HEUR stores with the model in seat 0 against the plain heuristic and HEUR with it in seat 1. Each store is 480
# games and is ingested to data/trajectories/. The serving flags are data/runs/m13-critic-sp/gen.sh's (the 12-09
# on-policy set), so the two sets differ in the jar and the seeds alone. The mode gate stays on (no -modegate).
# Idempotent on relaunch (the .done markers).
# Launch:
#   uv run python -m anvil.runs launch --name v2-scorer-gen --dir data/runs/v2-scorer/gen \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/v2t405-*' --watch 'data/trajectories/v2t405-*' \
#     -- bash scripts/v2_scorer_gen.sh
#   env: SELF (16), HEUR (4), SEED (20270211), JAR, CKPT, PORT, WORKERS; PREFIX (v2t405), GEN_DIR and N (480)
#   name another checkpoint's games (the third round's student games, scripts/v2_scorer_r3.sh).
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
D=${GEN_DIR:-$REPO/data/runs/v2-scorer/gen}; mkdir -p "$D"; P=${PREFIX:-v2t405}
JAR=${JAR:-data/runs/fb-pair-proof-20261210/forge-fbpair-2d10c8b369.jar}
CKPT=${CKPT:-data/training/big-run/iter-405/train/last.pt}
SELF=${SELF:-16}; HEUR=${HEUR:-4}; SEED=${SEED:-20270211}; PORT=${PORT:-50320}; WORKERS=${WORKERS:-24}; N=${N:-480}
uv run python -m anvil.bridge.server --mode model --ckpt "$CKPT" --port "$PORT" --pass-delta 0 --servers 2 \
  --sample --temperature 1.0 --mu-out "$D/mu-$(date +%Y%m%d-%H%M%S).jsonl" \
  --abilities data/embeddings/abil-cf2ca6ba-m13-qwen3 >> "$D/server.log" 2>&1 &
SPID=$!
trap 'kill -TERM $SPID 2>/dev/null; wait $SPID 2>/dev/null' EXIT
for i in $(seq 1 120); do (exec 3<>/dev/tcp/localhost/$PORT) 2>/dev/null && (exec 3<>/dev/tcp/localhost/$((PORT+1))) 2>/dev/null && break; sleep 2; done
sleep 5
B="grpc:localhost:$PORT,grpc:localhost:$((PORT+1))"
C="--pool --pool-format dc --format Commander --games-per-pair 2 --workers $WORKERS --bridge $B --obs --census --seed-base $SEED --reask --jar $JAR"
rc=0; k=0
one() {  # one PURPOSE CHUNK [extra harness flags]: a store of N games at the next start index, then its ingest
  local purpose=$1 chunk=$2; shift 2
  if [[ ! -f "$D/$purpose.done" ]]; then
    echo "== $purpose start-index $((k*N)) $(date +%T)"
    touch "$D/$purpose.start"
    if uv run python -m anvil.bridge.harness launch $C --games $N --start-index $((k*N)) --chunk "$chunk" "$@" \
         --purpose "$purpose" > "$D/h-$purpose.log" 2>&1; then
      # a run stopped with games outstanding exits 0 too: nothing is ingested or marked done unless it is complete
      if ! run=$(uv run python scripts/read_arms.py --purpose "$purpose" --after "$D/$purpose.start" --seed-base "$SEED" \
                   --start-index $((k*N)) --games "$N" 2>> "$D/h-$purpose.log"); then
        rc=1; echo "FAILED $purpose: no complete run of this launch (see $D/h-$purpose.log)"
      elif uv run python -m anvil.store ingest "$run" --pool-version "$(cat data/pool/CURRENT)" > "$D/ingest-$purpose.log" 2>&1; then echo "$run" > "$D/$purpose.done"
      else rc=1; echo "FAILED ingest $purpose"; fi
    else rc=1; echo "FAILED $purpose"; fi
  fi
  k=$((k+1))
}
for i in $(seq 0 $((SELF-1))); do one "$P-self$i" 2; done
for i in $(seq 0 $((HEUR-1))); do one "$P-h0x$i" 1 --bridge-seats 0; done
for i in $(seq 0 $((HEUR-1))); do one "$P-h1x$i" 1 --bridge-seats 1; done
echo "rc=$rc $(date +%T)"
exit $rc
