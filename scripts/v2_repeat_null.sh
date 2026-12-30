#!/usr/bin/env bash
# The repeat-launch null on a pool's games (`O-130`): one jar plays the same games in two launches, which must be the
# same games in their event records and result rows. Two answerers: `rec`, the heuristic on both seats with v2's frame
# written, and `rnd`, v2's random stand-in on both. The launches cut the games into other chunks, so that a worker's
# history differs too, and run side by side. Exits 3 where a game differs.
#   uv run python -m anvil.runs launch --name <NAME> --dir data/runs/<NAME> --watch 'data/runs/<NAME>-*-2*' \
#     --launched-by '<name> [<ref>]' --stall-min 30 -- env NAME=<NAME> POOL=precon bash scripts/v2_repeat_null.sh
#   env: NAME (needed); POOL (scripts/v2_pool.sh), GAMES, WORKERS (a launch's), SEED, JAR, WT (its fork checkout)
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO" || exit 1
NAME=${NAME:?}; GAMES=${GAMES:-240}; WORKERS=${WORKERS:-8}; SEED=${SEED:-20290101}
JAR=${JAR:-$REPO/data/runs/m14-b1/forge-b1-pin8b.jar}; WT=$(realpath "${WT:-../forge-b1c}")
OUT=$REPO/data/runs/$NAME; mkdir -p "$OUT"
. scripts/b1_lib.sh
. scripts/v2_pool.sh
jar_of_worktree
export FORGE_DIR=$WT ANVIL_EXTRA_JVM_OPTS="-XX:+UseParallelGC"

launch() { # its name, its chunk, the bridged seats, the seat's arguments
  uv run python -m anvil.bridge.harness launch "${POOL_ARGS[@]}" --games "$GAMES" --games-per-pair 1 --chunk "$2" \
    --workers "$WORKERS" --bridge local-random --bridge-seats "$3" --no-tape --purpose "$NAME-$1" --seed-base "$SEED" \
    --jar "$JAR" --forge-args "-v2frame beside-results$4" > "$OUT/$1.log" 2>&1 || log "$1 did not finish"
}
bad=0
for who in rec rnd; do
  seats=2 more=""; [[ $who == rnd ]] && seats=0,1 more=" -v2seat random"
  launch "$who-a" 5 "$seats" "$more" & launch "$who-b" 7 "$seats" "$more" & wait
  a=$(newest_run "$NAME-$who-a"); b=$(newest_run "$NAME-$who-b")
  uv run python scripts/b1_check_read.py same "$a" "$b" > "$OUT/$who-same.txt" 2>&1 || bad=1
  log "$who: $(cat "$OUT/$who-same.txt")"
done
[[ $bad == 0 ]] || { log "RESULT: a game differs between two launches"; exit 3; }
log "RESULT: every game is the same in both launches"
