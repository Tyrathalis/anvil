#!/usr/bin/env bash
# THE LOOKAHEAD PILOT'S SHAKEDOWN (docs/design/v2-lookahead-pilot.md, "The fit"; arm
# docs/data/arms/v2-lookahead-pilot.yaml). Before any strength read, each dose's served checkpoint plays 500 games
# against the plain heuristic, 250 a seat, at seed base 20270510, network alone, greedy, without the carry, on the
# generation's jar; iter-405 plays the same seeds. Then per dose (scripts/lookahead_reads.py shakedown): capped
# games, crashes (a skipped game is one), the first-attempt veto rate and the first-ask pass rate beside the
# teacher's on the same games, and the stops: ten or more capped games, a veto rate of 3.5% or more, any crash, a
# pass rate more than 2 points from the teacher's. A dose that stops does not go on to the strength reads
# (scripts/v2_lookahead_reads.sh refuses it).
# The games are on the evaluation schedule's matchups, one game a row (games-per-pair 1: the 250 indices cover the
# 200 rows once and the first 50 again), not the generation's: the stops guard the strength reads, which are on
# the schedule, and the reference figures the stops were set against (the teacher's 1.76% veto rate and 38 caps in
# 5,000) were read on it. No generation matchup is on the schedule, but the fit's anchor stores hold 433
# training-eligible games on 131 of the schedule's matchups, so the schedule is not wholly untrained-on (it is the
# read's own seeds that are new). Seed base 20270510 is used by no other read.
# Each arm is checked against its manifest (scripts/lookahead_reads.py verify); the verdict file (<tag>.verdict:
# go, stopped or no-read) is written by the read itself, after any earlier one is removed. A dose that stops does
# not go on to the strength reads; scripts/v2_lookahead_reads.sh names it as stopped, with its reasons, and reads
# line 3 on the doses that were read. A dose whose evidence is incomplete (no-read) stops the script with exit 4.
# Exit codes are scripts/v2_lookahead_lib.sh's (0 done, a stopped dose included; 3 stopped at a STOP; 4 a report
# that did not read). Idempotent on relaunch (the .done markers, bound to the checkpoint's sha256).
# Launch:
#   uv run python -m anvil.runs launch --name la-shakedown --dir data/runs/lookahead-pilot/shakedown \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/lash*' --stall-min 120 \
#     -- env DOSES="T05=<served checkpoint> T025=<served checkpoint>" bash scripts/v2_lookahead_shakedown.sh
#   env: DOSES (required: TAG=checkpoint, space-separated), GAMES (a seat, 250), GPP (1), WORKERS, PORT, JAR.
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
DOSES=${DOSES:?TAG=checkpoint for each dose, e.g. "T05=data/training/.../last.pt T025=..."}
D=${OUT_DIR:-$REPO/data/runs/lookahead-pilot/shakedown}; mkdir -p "$D"
SEED=${SEED:-20270510}; GAMES=${GAMES:-250}; GPP=${GPP:-1}; WORKERS=${WORKERS:-24}; PORT=${PORT:-50334}; SERVERS=0
PAIRS=${PAIRS:-data/runs/d5arm-d0-s0-20260714-143546/pairs.txt}
JAR=${JAR:-$REPO/data/runs/optid-proof-20261213/forge-optid-a56adb3c27.jar}
JAR_SHA=${JAR_SHA:-cb9b6c55555a6a32988c6e31ed91ae6b850db5c4f434f7f3c81904f5b4693277}
TEACHER=${TEACHER:-data/training/big-run/iter-405/train/last.pt}
ABIL=${ABIL:-data/embeddings/abil-cf2ca6ba-m13-qwen3}
SERVER_ARGS="--abilities $ABIL --no-carry"
# the first-ask pass rate reads every priority ask of a game from the census: raise its byte cap as the generation does
RAWCAP=${RAWCAP:-268435456}
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true -Danvil.census.rawcap=$RAWCAP"
QUIET_FLAG=(); [[ -n ${QUIET:-} ]] && QUIET_FLAG=(--quiet)
PY=${PY:-"uv run python"}
PRODUCTION=1
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
preflight

# arm TAG CKPT: the network alone on the shakedown's seeds, under its own manifest, resumed at the game
arm() {
  local tag=$1 ckpt=$2
  local role=dose; [[ $tag == 405 ]] && role=teacher
  write_manifest "$D/$tag.manifest.json" shakedown "$role" "$PAIRS" "$SEED" "$GAMES" "$GPP" "$ckpt" "$ABIL" "" "$SERVER_ARGS"
  run_read "$D/$tag" "lash$tag" "$SEED" "$ckpt" "$D/$tag.manifest.json" 0 --games "$GAMES" --games-per-pair "$GPP" \
    --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PAIRS" "--server-args=$SERVER_ARGS"
}

log "shakedown: doses '$DOSES' teacher $TEACHER seed $SEED games $GAMES/seat gpp $GPP"
arm 405 "$TEACHER"
bad=0
for spec in $DOSES; do
  tag=${spec%%=*}; ckpt=${spec#*=}
  [[ $tag == 405 ]] && { log "the tag 405 is the teacher's"; exit 2; }
  stop_check "the shakedown of $tag"
  arm "$tag" "$ckpt"
  rm -f "$D/$tag.verdict" "$D/$tag.json" "$D/DONE"
  rc=0
  $PY scripts/lookahead_reads.py shakedown --tag "$tag" --ckpt "$ckpt" --dose "$(cat "$D/$tag.done")" \
    --teacher "$(cat "$D/405.done")" --verdict "$D/$tag.verdict" --out "$D/$tag.json" > "$D/$tag.txt" 2>&1 || rc=$?
  tee -a "$D/queue.log" < "$D/$tag.txt"
  if [[ $rc -ne 0 ]]; then log "$tag: the shakedown did not read (rc $rc): no verdict to go on"; bad=1; continue; fi
  log "$tag: $(cat "$D/$tag.verdict")"
done
[[ $bad -eq 0 ]] || exit 4
log "shakedown done"; echo OK > "$D/DONE"
