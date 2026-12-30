#!/usr/bin/env bash
# A read of play (docs/design/v2-first-rung.md, section 3; docs/design/v2-second-run.md): a state plays the heuristic
# with every task served, the most likely answer taken. Seats 0 and 1 play the same matchups and seeds, GAMES/2 each,
# in two runs, data/runs/<NAME>-s0-2* and -s1-2*. The matchups:
#   POOL=dc                      the reference reads' schedule (docs/data/arms/era4-refs.yaml)
#   POOL=precon                  the pool's training decks, five games a matchup, drawn by SEED
#   POOL=precon DECKS=heldout    the read seat plays a held-out deck against a training deck, one game a matchup
#                                (scripts/v2_heldout_pairs.py); STATE=heuristic plays the same games with the heuristic
#                                on both seats, the mirror a read of kind v2-paired takes with `mirror: true`
# A second call resumes a run that is not whole at its game. Close with scripts/v2_arm_close.py.
#   uv run python -m anvil.runs launch --name <NAME> --dir data/runs/<NAME> --watch 'data/runs/<NAME>-s?-2*' \
#     --launched-by '<name> [<ref>]' --stall-min 30 -- env NAME=<NAME> STATE=<run>/iter-NNNN bash scripts/v2_rung_play.sh
#   env: NAME, STATE (needed); POOL, DECKS, GAMES, SEED (the reference reads' by default on dc, needed on another pool), WORKERS, PORT, JAR, WT (its fork checkout), SERVE (default --serve-all)
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO" || exit 1
NAME=${NAME:?}; STATE=${STATE:?}; GAMES=${GAMES:-1000}; WORKERS=${WORKERS:-16}; PORT=${PORT:-50181}
JAR=${JAR:-$REPO/data/runs/m14-b1/forge-b1-pin8b.jar}; WT=$(realpath "${WT:-../forge-b1c}")
OUT=$REPO/data/runs/$NAME; mkdir -p "$OUT"
. scripts/b1_lib.sh
. scripts/v2_pool.sh
jar_of_worktree
[[ $POOL != dc ]] || SEED=${SEED:-20261107}
: "${SEED:?the seed base of a read on the pool $POOL}"
case $POOL-${DECKS:-train} in
  dc-train) games=(--pairs-file data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt --pool-version "$POOL_VERSION" --games-per-pair 5) ;;
  precon-train) games=("${POOL_ARGS[@]}" --games-per-pair 5) ;;
  precon-heldout) uv run python scripts/v2_heldout_pairs.py --games $((GAMES / 2)) --seed "$SEED" --out "$OUT" || exit 1 ;;
  *) log "no decks $DECKS on the pool $POOL"; exit 2 ;;
esac
export FORGE_DIR=$WT ANVIL_EXTRA_JVM_OPTS="-XX:+UseParallelGC"
trap unserve EXIT

if [[ $STATE == heuristic ]]; then
  seat_of() { echo 2; }; seat_args=""
else
  seat_of() { echo "$1"; }
  seat_args=" -v2seat wire:127.0.0.1:$PORT -v2ckpt $(basename "$(dirname "$(dirname "$STATE")")")-$(basename "$STATE")"
  serve play "$OUT/counters.$(date +%s).json" --state "$STATE" ${SERVE:---serve-all} || exit 1
fi
for seat in 0 1; do
  [[ ${DECKS:-train} != heldout ]] || games=(--pairs-file "$OUT/pairs-s$seat.txt" --pool-version "$POOL_VERSION" --games-per-pair 1)
  run=$(newest_run "$NAME-s$seat")
  if [[ -n "$run" ]]; then
    uv run python -m anvil.bridge.harness resume "$run" || { log "seat $seat did not resume"; exit 1; }
  else
    uv run python -m anvil.bridge.harness launch "${games[@]}" --games $((GAMES / 2)) \
      --chunk 5 --workers "$WORKERS" --bridge local-random --bridge-seats "$(seat_of $seat)" --no-tape --yield-gpu \
      --purpose "$NAME-s$seat" --seed-base "$SEED" --jar "$JAR" \
      --forge-args "-v2frame beside-results$seat_args" \
      || { log "seat $seat did not finish"; exit 1; }
  fi
  log "seat $seat is played: $(newest_run "$NAME-s$seat")"
done
