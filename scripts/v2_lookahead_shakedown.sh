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
# The doses are the fit's (scripts/lookahead_reads.py doses on FIT, scripts/lookahead_fit_grid.py's --out): the
# grid must be the production fit (its contract: the plan's grid, rule and output, the frozen teacher, and as its
# runs the searched runs line 1 names, read from the generation's completion under GEN_DIR and T2_DIR), and each
# dose's served checkpoint is the one its selection-T<T>.json chose, bound through the chosen evaluation and the
# fit's completion record by content; a dose the selection dropped is not played and is named dropped, with the
# selection's reason, in doses.json beside the verdicts. The decks of the
# schedule are checked installed as the pool built them before anything plays.
# Each arm is checked against its manifest (scripts/lookahead_reads.py verify); the verdict file (<tag>.verdict:
# go, stopped or no-read) is written by the read itself, after any earlier one is removed, and the read records
# both checkpoints' hashes in <tag>.json. A dose that stops does
# not go on to the strength reads; scripts/v2_lookahead_reads.sh names it as stopped, with its reasons, and reads
# line 3 on the doses that were read. A dose whose evidence is incomplete (no-read) stops the script with exit 4.
# Exit codes are scripts/v2_lookahead_lib.sh's (0 done, a stopped dose included; 3 stopped at a STOP; 4 a report
# that did not read). Idempotent on relaunch (each arm's completion record, bound to its manifest and checkpoint).
# Launch:
#   uv run python -m anvil.runs launch --name la-shakedown --dir data/runs/lookahead-pilot/shakedown \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/lash*' --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_lookahead_shakedown.sh
#   env: FIT (the fit grid's directory, data/runs/lookahead-pilot/fit), GEN_DIR, T2_DIR, WORKERS, PORT, JAR.
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
FIT=${FIT:-$REPO/data/runs/lookahead-pilot/fit}
GEN_DIR=${GEN_DIR:-$REPO/data/runs/lookahead-pilot/gen}; T2_DIR=${T2_DIR:-$REPO/data/runs/lookahead-pilot/t2}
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
$PY scripts/lookahead_reads.py decks --pairs "$PAIRS" >> "$D/queue.log" 2>&1 \
  || { log "the decks are not installed as the pool built them (see $D/queue.log)"; exit 1; }
# the doses: the fit's selections, and nothing else
DOSE_LINES=$($PY scripts/lookahead_reads.py doses --fit "$FIT" --teacher-ckpt "$TEACHER" --gen "$GEN_DIR" --t2 "$T2_DIR" \
  --out "$D/doses.json" 2>>"$D/queue.log") \
  || { log "the fit's selections under $FIT do not read (see $D/queue.log)"; exit 1; }

# arm TAG CKPT: the network alone on the shakedown's seeds, under its own manifest, resumed at the game
arm() {
  local tag=$1 ckpt=$2
  local role=dose; [[ $tag == 405 ]] && role=teacher
  write_manifest "$D/$tag.manifest.json" shakedown "$role" "$PAIRS" "$SEED" "$GAMES" "$GPP" "$ckpt" "$ABIL" "" "$SERVER_ARGS"
  run_read "$D/$tag" "lash$tag" "$SEED" "$ckpt" "$D/$tag.manifest.json" 0 --games "$GAMES" --games-per-pair "$GPP" \
    --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PAIRS" "--server-args=$SERVER_ARGS"
}

log "shakedown: doses from $FIT: $(echo "$DOSE_LINES" | tr '\n' ';') teacher $TEACHER seed $SEED games $GAMES/seat gpp $GPP"
# the teacher's arm is the reference of every dose played; with every dose dropped there is none to play
if grep -q '^read ' <<< "$DOSE_LINES"; then arm 405 "$TEACHER"; else log "shakedown: every dose is dropped; nothing is played"; fi
bad=0; PLAYED=()
while read -r kind tag ckpt <&3; do
  if [[ $kind == dropped ]]; then log "$tag: dropped at the fit's selection ($ckpt): not played"; continue; fi
  [[ $kind == read && -n $tag && -f $ckpt ]] || { log "the fit's doses do not read: $kind $tag $ckpt"; exit 1; }
  PLAYED+=("$tag")
  stop_check "the shakedown of $tag"
  arm "$tag" "$ckpt"
  rm -f "$D/$tag.verdict" "$D/$tag.json" "$D/DONE" || { log "the old verdict cannot be removed"; exit 1; }
  rc=0
  $PY scripts/lookahead_reads.py shakedown --tag "$tag" --ckpt "$ckpt" --teacher-ckpt "$TEACHER" \
    --dose "$(cat "$D/$tag.done")" --teacher "$(cat "$D/405.done")" --verdict "$D/$tag.verdict" --out "$D/$tag.json" \
    > "$D/$tag.txt" 2>&1 || rc=$?
  tee -a "$D/queue.log" < "$D/$tag.txt"
  if [[ $rc -ne 0 ]]; then log "$tag: the shakedown did not read (rc $rc): no verdict to go on"; bad=1; continue; fi
  log "$tag: $(cat "$D/$tag.verdict")"
done 3<<< "$DOSE_LINES"
[[ $bad -eq 0 ]] || exit 4
# the shakedown's completion: the digests of the doses it read and of the report of each dose it played, and of
# nothing else (lookahead_reads.py stage_files), published atomically
{
  h=$(sha_of "$D/doses.json") || exit 1; echo "doses.json $h"
  for tag in "${PLAYED[@]}"; do
    h=$(sha_of "$D/$tag.json") || exit 1; echo "$tag.json $h"
  done
} > "$D/DONE.tmp" && mv "$D/DONE.tmp" "$D/DONE" || { log "DONE could not be written"; exit 1; }
log "shakedown done"
