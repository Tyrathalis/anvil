#!/usr/bin/env bash
# The first rung's look at play (docs/design/v2-first-rung.md, section 3): a fit's state plays the heuristic with every
# task served, the most likely answer taken. Seats 0 and 1 play the same matchups and seeds, the first GAMES/2 of the
# reference reads' schedule (docs/data/arms/era4-refs.yaml), in two runs, data/runs/<NAME>-s0-2* and -s1-2*.
# A second call resumes a run that is not whole at its game. Close with scripts/v2_arm_close.py.
#   uv run python -m anvil.runs launch --name <NAME> --dir data/runs/<NAME> --watch 'data/runs/<NAME>-s?-2*' \
#     --launched-by '<name> [<ref>]' --stall-min 30 -- env NAME=<NAME> STATE=<run>/iter-NNNN bash scripts/v2_rung_play.sh
#   env: NAME, STATE (needed); GAMES, SEED (the reference reads' by default), WORKERS, PORT, JAR, WT (its fork checkout), SERVE (default --serve-all)
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO" || exit 1
NAME=${NAME:?}; STATE=${STATE:?}; GAMES=${GAMES:-1000}; WORKERS=${WORKERS:-16}; PORT=${PORT:-50181}
JAR=${JAR:-$REPO/data/runs/m14-b1/forge-b1-pin8b.jar}; WT=$(realpath "${WT:-../forge-b1c}")
PAIRS=data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt; SEED=${SEED:-20261107}
OUT=$REPO/data/runs/$NAME; mkdir -p "$OUT"
. scripts/b1_lib.sh
jar_of_worktree
export FORGE_DIR=$WT ANVIL_EXTRA_JVM_OPTS="-XX:+UseParallelGC"
trap unserve EXIT

serve play "$OUT/counters.$(date +%s).json" --state "$STATE" ${SERVE:---serve-all} || exit 1
for seat in 0 1; do
  run=$(newest_run "$NAME-s$seat")
  if [[ -n "$run" ]]; then
    uv run python -m anvil.bridge.harness resume "$run" || { log "seat $seat did not resume"; exit 1; }
  else
    uv run python -m anvil.bridge.harness launch --pairs-file "$PAIRS" --games-per-pair 5 --games $((GAMES / 2)) \
      --chunk 5 --workers "$WORKERS" --bridge local-random --bridge-seats $seat --no-tape --yield-gpu \
      --purpose "$NAME-s$seat" --pool-version cf2ca6ba --seed-base $SEED --jar "$JAR" \
      --forge-args "-v2frame beside-results -v2seat wire:127.0.0.1:$PORT -v2ckpt $(basename "$(dirname "$(dirname "$STATE")")")-$(basename "$STATE")" \
      || { log "seat $seat did not finish"; exit 1; }
  fi
  log "seat $seat is played: $(newest_run "$NAME-s$seat")"
done
