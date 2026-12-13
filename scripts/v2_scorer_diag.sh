#!/usr/bin/env bash
# THE SCORER PILOT'S DIAGNOSES AFTER A FAILED PASS LINE (docs/design/v2-scorer-pilot.md, amendments 3 and 5; O-071).
#   drift  the 96,000 checkpoint plays 480 self-play games sampled at temperature 1 on an unused seed base, as the
#          teacher's stores were made; iter-405 labels every game (--eval-only --split all). Beside it, the same
#          checkpoint's held-out figure on the self-play stores alone.
#   carry  iter-405 read without its plan vector and schedule tokens (the server's --no-carry) on the plain read's
#          5,000 games, paired with the 96,000 checkpoint's arms and with iter-405's arms on file.
# Idempotent on relaunch (the .done markers). A paired comparison that fails is printed as FAILED and the script
# exits 1 (scripts/read_lib.sh). A run directory is resolved by scripts/read_arms.py, from this launch's own records.
# Launch:
#   uv run python -m anvil.runs launch --name v2-scorer-diag --dir data/runs/v2-scorer/diag --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/v2drift-*' --watch 'data/runs/promo-i405nocarry*' \
#     --stall-min 120 -- bash scripts/v2_scorer_diag.sh
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
D=$REPO/data/runs/v2-scorer/diag; mkdir -p "$D"
JAR=$REPO/data/runs/fb-pair-proof-20261210/forge-fbpair-2d10c8b369.jar
TEACHER=data/training/big-run/iter-405/train/last.pt
STUDENT=data/training/v2-scorer-pilot/b96k/last.pt
ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
SEED=${SEED:-20270315}; PORT=${PORT:-50330}; WORKERS=${WORKERS:-24}
source scripts/read_lib.sh
evalonly() { uv run python -m anvil.training.scorer_distill --teacher "$TEACHER" --abilities "$ABIL" --eval-only "$STUDENT" "$@"; }

if [[ ! -f "$D/drift.done" ]]; then
  echo "== drift: 480 self-play games of the 96,000 checkpoint, seed base $SEED $(date +%T)"
  uv run python -m anvil.bridge.server --mode model --ckpt "$STUDENT" --port "$PORT" --pass-delta 0 --servers 2 \
    --sample --temperature 1.0 --mu-out "$D/mu-drift.jsonl" --abilities "$ABIL" >> "$D/server.log" 2>&1 &
  SPID=$!
  for i in $(seq 1 120); do (exec 3<>/dev/tcp/localhost/$PORT) 2>/dev/null && (exec 3<>/dev/tcp/localhost/$((PORT+1))) 2>/dev/null && break; sleep 2; done
  sleep 5
  touch "$D/drift.start"
  uv run python -m anvil.bridge.harness launch --pool --pool-format dc --format Commander --games-per-pair 2 \
    --workers "$WORKERS" --bridge "grpc:localhost:$PORT,grpc:localhost:$((PORT+1))" --obs --census --seed-base "$SEED" \
    --reask --jar "$JAR" --games 480 --start-index 0 --chunk 2 --purpose v2drift-b96k > "$D/h-drift.log" 2>&1
  hrc=$?
  kill -TERM $SPID 2>/dev/null; wait $SPID 2>/dev/null
  [[ $hrc -eq 0 ]] || { echo "FAILED drift games"; exit 1; }
  run=$(uv run python scripts/read_arms.py --purpose v2drift-b96k --after "$D/drift.start" --seed-base "$SEED" \
          --start-index 0 --games 480) || { echo "FAILED drift run: no complete run of this launch"; exit 1; }
  uv run python -m anvil.store ingest "$run" --pool-version "$(cat data/pool/CURRENT)" > "$D/ingest-drift.log" 2>&1 \
    || { echo "FAILED drift ingest"; exit 1; }
  store=data/trajectories/$(basename "$run")
  evalonly --stores "$store" --split all --out "$D/drift-own" >> "$D/eval.log" 2>&1 || { echo "FAILED drift eval"; exit 1; }
  SP=$(ls -d data/trajectories/onp405-[0-7]-* data/trajectories/v2t405-self* | tr '\n' ',')
  evalonly --stores "$SP" --split val --out "$D/drift-heldout" >> "$D/eval.log" 2>&1 || { echo "FAILED held-out eval"; exit 1; }
  echo "$store" > "$D/drift.done"
fi

if [[ ! -f "$D/carry.done" ]]; then
  echo "== carry: iter-405 without its plan vector and schedule tokens, seeds 20261107 $(date +%T)"
  touch "$D/carry.start"
  nice -n 19 uv run python scripts/final_read.py --ckpt "$TEACHER" --name promo-i405nocarry --games 2500 --games-per-pair 5 \
    --seed-base 20261107 --workers "$WORKERS" --port 50086 --servers 0 --jar "$JAR" --skip-ante \
    --server-args "--abilities $ABIL --no-carry" >> "$D/carry.log" 2>&1 || { echo "FAILED carry read"; exit 1; }
  A=$(uv run python scripts/read_arms.py --read promo-i405nocarry --after "$D/carry.start" --seed-base 20261107) \
    || { echo "FAILED carry arms"; exit 1; }
  echo "$A" > "$D/carry.done"
fi
A=$(cat "$D/carry.done")
S=$(cat data/runs/v2-scorer/reads/b96k/plain.done)
REF=data/runs/promo-i405pinarm-s0-20261130-195845,data/runs/promo-i405pinarm-s1-20261130-195845
: > "$D/carry.paired.txt"
pair_into "$D/carry.paired.txt" "the 96,000 checkpoint minus iter-405 without the carry" "$S" "$A"
pair_into "$D/carry.paired.txt" "iter-405 without the carry minus iter-405 on file" "$A" "$REF"
cat "$D/carry.paired.txt"
pairs_ok || exit 1
echo "diag done $(date +%T)"
