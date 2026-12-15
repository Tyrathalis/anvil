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
# Another round of the recipe is its arm file's to say: with LOOKAHEAD_ARM=<arm> in the environment, every
# default below (the round's directory, the reads' name, the seed base and counts, the jar, the teacher and its
# tag, the ability table, the census cap) is read from that arm's `seeds` block (scripts/lookahead_reads.py
# round-env), and the doses, the manifests and the completion are that arm's. Unset, this is the pilot's
# shakedown as it ran. The second round's is played by its chain, scripts/v2_lookahead_round2.sh.
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
PY=${PY:-"uv run python"}
DEF_DIR=data/runs/lookahead-pilot; DEF_SEED=20270510; DEF_GAMES=250; DEF_GPP=1
DEF_PAIRS=data/runs/d5arm-d0-s0-20260714-143546/pairs.txt
DEF_JAR=data/runs/optid-proof-20261213/forge-optid-a56adb3c27.jar
DEF_JAR_SHA=cb9b6c55555a6a32988c6e31ed91ae6b850db5c4f434f7f3c81904f5b4693277
DEF_TEACHER=data/training/big-run/iter-405/train/last.pt
DEF_ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3; DEF_RAWCAP=268435456
TTAG=405        # the teacher's tag: its arm is <dir>/$TTAG, its read ${SHAKE_NAME}$TTAG
SHAKE_NAME=lash
if [[ -n ${LOOKAHEAD_ARM:-} ]]; then
  # the selected arm's round, in place of the pilot's values above
  export LOOKAHEAD_ARM
  ROUND_ENV=$($PY scripts/lookahead_reads.py round-env) \
    || { echo "the round of LOOKAHEAD_ARM=$LOOKAHEAD_ARM does not read"; exit 1; }
  eval "$ROUND_ENV"
  DEF_DIR=$LA_DIR; DEF_SEED=$LA_SHAKE_SEED; DEF_GAMES=$LA_SHAKE_GAMES; DEF_GPP=$LA_SHAKE_GPP
  DEF_PAIRS=$LA_SCHEDULE; DEF_JAR=$LA_JAR; DEF_JAR_SHA=$LA_JAR_SHA; DEF_TEACHER=$LA_TEACHER; DEF_ABIL=$LA_ABIL
  DEF_RAWCAP=$LA_RAWCAP; TTAG=$LA_TEACHER_TAG; SHAKE_NAME=$LA_SHAKE_NAME
fi
FIT=${FIT:-$REPO/$DEF_DIR/fit}
GEN_DIR=${GEN_DIR:-$REPO/$DEF_DIR/gen}; T2_DIR=${T2_DIR:-$REPO/$DEF_DIR/t2}
D=${OUT_DIR:-$REPO/$DEF_DIR/shakedown}
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
fence_round "$D" "${CHAIN_DIR:-}" -- "$SHAKE_NAME"   # before the directory is made: another round's is never written
mkdir -p "$D"
SEED=${SEED:-$DEF_SEED}; GAMES=${GAMES:-$DEF_GAMES}; GPP=${GPP:-$DEF_GPP}; WORKERS=${WORKERS:-24}; PORT=${PORT:-50334}; SERVERS=0
PAIRS=${PAIRS:-$DEF_PAIRS}
JAR=${JAR:-$REPO/$DEF_JAR}
JAR_SHA=${JAR_SHA:-$DEF_JAR_SHA}
TEACHER=${TEACHER:-$DEF_TEACHER}
ABIL=${ABIL:-$DEF_ABIL}
SERVER_ARGS="--abilities $ABIL --no-carry"
# the first-ask pass rate reads every priority ask of a game from the census: raise its byte cap as the generation does
RAWCAP=${RAWCAP:-$DEF_RAWCAP}
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true -Danvil.census.rawcap=$RAWCAP"
QUIET_FLAG=(); [[ -n ${QUIET:-} ]] && QUIET_FLAG=(--quiet)
PRODUCTION=1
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
  local role=dose; [[ $tag == "$TTAG" ]] && role=teacher
  write_manifest "$D/$tag.manifest.json" shakedown "$role" "$PAIRS" "$SEED" "$GAMES" "$GPP" "$ckpt" "$ABIL" "" "$SERVER_ARGS"
  run_read "$D/$tag" "$SHAKE_NAME$tag" "$SEED" "$ckpt" "$D/$tag.manifest.json" 0 --games "$GAMES" --games-per-pair "$GPP" \
    --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PAIRS" "--server-args=$SERVER_ARGS"
}

log "shakedown: doses from $FIT: $(echo "$DOSE_LINES" | tr '\n' ';') teacher $TEACHER seed $SEED games $GAMES/seat gpp $GPP"
# the teacher's arm is the reference of every dose played; with every dose dropped there is none to play
if grep -q '^read ' <<< "$DOSE_LINES"; then arm "$TTAG" "$TEACHER"; else log "shakedown: every dose is dropped; nothing is played"; fi
bad=0; PLAYED=()
while read -r kind tag ckpt <&3; do
  if [[ $kind == dropped ]]; then log "$tag: dropped at the fit's selection ($ckpt): not played"; continue; fi
  [[ $kind == read && -n $tag && -f $ckpt ]] || { log "the fit's doses do not read: $kind $tag $ckpt"; exit 1; }
  [[ $tag != "$TTAG" ]] || { log "the dose $tag carries the teacher's tag: its arm would be the teacher's"; exit 1; }
  PLAYED+=("$tag")
  stop_check "the shakedown of $tag"
  arm "$tag" "$ckpt"
  rm -f "$D/$tag.verdict" "$D/$tag.json" "$D/DONE" || { log "the old verdict cannot be removed"; exit 1; }
  rc=0
  $PY scripts/lookahead_reads.py shakedown --tag "$tag" --ckpt "$ckpt" --teacher-ckpt "$TEACHER" \
    --dose "$(cat "$D/$tag.done")" --teacher "$(cat "$D/$TTAG.done")" --verdict "$D/$tag.verdict" --out "$D/$tag.json" \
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
