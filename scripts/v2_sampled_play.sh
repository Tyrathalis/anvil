#!/usr/bin/env bash
# Games for the outcome's calibration (docs/design/m14-plan.md, Build 3, item 5): a fit's state plays with each answer
# drawn at temperature 1 and only the tasks its held-out read let through. Half the games are self-play and half are
# against the heuristic, a quarter from each seat, as data/runs/<NAME>-self-2*, -s0-2* and -s1-2*. No strength is read
# from them, and their seed base is no other run's. A second call resumes a run that is not whole at its game.
#   uv run python -m anvil.runs launch --name <NAME> --dir data/runs/<NAME> --watch 'data/runs/<NAME>-*-2*' \
#     --launched-by '<name> [<ref>]' --stall-min 30 -- env NAME=<NAME> STATE=<run>/iter-NNNN READ=<fit read>.json \
#     SEED=<base> bash scripts/v2_sampled_play.sh
#   env: NAME, STATE, READ, SEED (needed); POOL (scripts/v2_pool.sh), GAMES, WORKERS, PORT, SALT, JAR, WT (its fork checkout)
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO" || exit 1
NAME=${NAME:?}; STATE=${STATE:?}; READ=${READ:?}; SEED=${SEED:?}
GAMES=${GAMES:-1000}; WORKERS=${WORKERS:-16}; PORT=${PORT:-50181}; SALT=${SALT:-1}
JAR=${JAR:-$REPO/data/runs/m14-b1/forge-b1-pin8b.jar}; WT=$(realpath "${WT:-../forge-b1c}")
OUT=$REPO/data/runs/$NAME; mkdir -p "$OUT"
. scripts/b1_lib.sh
. scripts/v2_pool.sh
jar_of_worktree
export FORGE_DIR=$WT ANVIL_EXTRA_JVM_OPTS="-XX:+UseParallelGC"
trap unserve EXIT

serve play "$OUT/counters.$(date +%s).json" --state "$STATE" --approved "$READ" --sample --salt "$SALT" || exit 1
part() { # its name, its games, the first game's index in the seed stream, then the seats' argument
  local run part=$1 games=$2 start=$3; shift 3
  run=$(newest_run "$NAME-$part")
  if [[ -n "$run" ]]; then
    uv run python -m anvil.bridge.harness resume "$run" || { log "$part did not resume"; exit 1; }
  else
    uv run python -m anvil.bridge.harness launch "${POOL_ARGS[@]}" --games-per-pair 1 --games "$games" --start-index "$start" \
      --chunk 5 --workers "$WORKERS" --bridge local-random "$@" --no-tape --yield-gpu \
      --purpose "$NAME-$part" --seed-base "$SEED" --jar "$JAR" \
      --forge-args "-v2frame beside-results -v2seat wire:127.0.0.1:$PORT -v2ckpt $(basename "$(dirname "$(dirname "$STATE")")")-$(basename "$STATE")" \
      || { log "$part did not finish"; exit 1; }
  fi
  log "$part is played: $(newest_run "$NAME-$part")"
}
part self $((GAMES / 2)) 0
part s0 $((GAMES / 4)) $((GAMES / 2)) --bridge-seats 0
part s1 $((GAMES / 4)) $((GAMES * 3 / 4)) --bridge-seats 1
