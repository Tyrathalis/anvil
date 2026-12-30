#!/usr/bin/env bash
# The heuristic's label games of the first rung (docs/design/v2-first-rung.md, step 2): the held-out games, then the
# training games, whose first 11,520 and 23,040 are the small budgets. The same command starts them and resumes them
# at the game. It makes room for other work: no new worker starts while another program computes on the GPU, or while
# under MEM_FLOOR gigabytes of memory are free; the live workers finish their games, five at most.
# Exit codes: 0 both sets are whole, 1 a failure, 3 stopped by a STOP file.
#   uv run python -m anvil.runs launch --name v2-labels --dir data/runs/v2-labels --watch 'data/runs/v2-labels-*-2*' \
#     --launched-by '<name> [<ref>]' --stall-min 30 --resume-on-gone -- bash scripts/v2_label_games.sh
#   env: POOL (scripts/v2_pool.sh); NAME, HELD, TRAIN, WORKERS (a smoke's), HELD_SEED, TRAIN_SEED; JAR, WT (its fork checkout, which must stay at the jar's commit)
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO" || exit 1
NAME=${NAME:-v2-labels}; HELD=${HELD:-4608}; TRAIN=${TRAIN:-46080}; WORKERS=${WORKERS:-16}
JAR=${JAR:-data/runs/m14-b1/forge-b1-pin8b.jar}
export FORGE_DIR; FORGE_DIR=$(realpath "${WT:-../forge-b1c}")
export ANVIL_EXTRA_JVM_OPTS="-XX:+UseParallelGC" ANVIL_GEN_MEM_FLOOR_GB=${MEM_FLOOR:-10}
export DISPLAY=${DISPLAY:-:0} XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
. scripts/v2_pool.sh
mkdir -p "data/runs/$NAME"

play() { # the set, its games, its seed base
  local run rc
  [[ -e "data/runs/$NAME/STOP" ]] && exit 3
  run=$(ls -d "data/runs/$NAME-$1"-2*/run.json 2>/dev/null | head -1); run=${run%/run.json}
  if [[ -n "$run" ]]; then
    uv run python -m anvil.bridge.harness resume "$run"; rc=$?
  else
    uv run python -m anvil.bridge.harness launch "${POOL_ARGS[@]}" --games "$2" --games-per-pair 1 --chunk 5 \
      --workers "$WORKERS" --bridge local-random --bridge-seats 2 --no-tape --yield-gpu --purpose "$NAME-$1" \
      --seed-base "$3" --jar "$JAR" --forge-args "-v2frame beside-results"; rc=$?
    run=$(ls -d "data/runs/$NAME-$1"-2* 2>/dev/null | head -1)
  fi
  [[ $rc == 0 ]] || { echo "[labels] $1: the harness exited $rc"; exit 1; }
  uv run python -m anvil.bridge.harness status "$run" | tee "data/runs/$NAME/$1.status"
  [[ -e "$run/STOP" || -e "data/runs/$NAME/STOP" ]] && exit 3
  grep -q "\[complete\]" "data/runs/$NAME/$1.status" || { echo "[labels] $1 is not whole"; exit 1; }
}

play held "$HELD" "${HELD_SEED:-20271001}"
play train "$TRAIN" "${TRAIN_SEED:-20272001}"
