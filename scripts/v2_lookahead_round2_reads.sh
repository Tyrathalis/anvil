#!/usr/bin/env bash
# THE SECOND ROUND'S STRENGTH READ (docs/design/v2-lookahead-round2.md, "What it is", 4, and lines 4 to 7; arm
# docs/data/arms/v2-lookahead-round2.yaml). Every read is network alone, greedy, without the carry, on the
# pilot's jar, against the plain heuristic, on the evaluation schedule at the round's two strength seed bases,
# 2,500 games a seat a base. In order:
#   ref      iter-405 (the first step's teacher; the manifest's role `reference`).
#   teacher  la-T05 (this round's teacher).
#   dose     la-R2, the fit's served checkpoint, and only if its shakedown's verdict is go.
#   lines    scripts/lookahead_reads.py round2-lines: la-R2 minus la-T05 (the line), la-R2 minus iter-405, la-T05
#            minus iter-405 on the new bases, and la-T05 minus iter-405 pooled over the new bases and the
#            pilot's; then lines 4 to 6 on the by-game t of la-R2 minus la-T05 (adds at 2 or more, does not add
#            under 1, unclear between), written to lines.json with the evidence's digests. There is no head to
#            head, no precon read and no doubling.
# Nothing here names the round: the directory, the reads' names, the seed bases, the counts, the jar, the
# checkpoints and their tags are the arm's `seeds` (scripts/lookahead_reads.py round-env, under
# LOOKAHEAD_ARM, which this driver sets to v2-lookahead-round2 unless it is given). The pilot's own strength
# arms, which the pooled read takes, are read through the pilot's completion records and never written.
# The decision is recomputed from verified evidence (round2-lines): line 1 from the generation's completion, the
# production fit's one dose, its shakedown, and each strength arm through its completion record under the
# round's registered recipe. lines.json is removed before a stage changes the evidence and written anew by the
# lines stage, so a stale decision never stands. With the dose not a go (dropped at the fit's selection, line 2;
# stopped at its shakedown, line 3) nothing is played and the driver is done: that line ended the round.
# Exit codes are scripts/v2_lookahead_lib.sh's: 0 done, 1 a failure, 3 stopped (a STOP between stages or
# reaching a read; a pause only when `anvil.runs pause` wrote it), 4 a report that did not read (the lines are
# written when only a read beside them did not read). The same command resumes.
# The round's chain, scripts/v2_lookahead_round2.sh, runs this as its last stage. Alone:
#   uv run python -m anvil.runs launch --name la-round2-reads --dir data/runs/lookahead-round2/reads --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/l2rd*' --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_lookahead_round2_reads.sh
#   env: STAGES ("ref teacher dose lines"), WORKERS, PORT, QUIET=1; for a test OUT_DIR, FIT, SHAKE_DIR, GEN_DIR.
set -u -o pipefail
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
export LOOKAHEAD_ARM=${LOOKAHEAD_ARM:-v2-lookahead-round2}
PY=${PY:-"uv run python"}
ROUND_ENV=$($PY scripts/lookahead_reads.py round-env) \
  || { echo "the round of LOOKAHEAD_ARM=$LOOKAHEAD_ARM does not read"; exit 1; }
eval "$ROUND_ENV"
[[ -n ${LA_REFERENCE:-} && -n ${LA_REFERENCE_TAG:-} && ${LA_DOSE_TAGS:-} != *" "* && -n ${LA_DOSE_TAGS:-} ]] \
  || { echo "$LOOKAHEAD_ARM is not a second step (one dose, and a reference beside the teacher)"; exit 2; }
FIT=${FIT:-$REPO/$LA_DIR/fit}
D=${OUT_DIR:-$REPO/$LA_DIR/reads}
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
fence_round "$D" "${CHAIN_DIR:-}" -- "$LA_READ_NAME"   # before the directory is made: another round's is never written
mkdir -p "$D"
SHAKE_DIR=${SHAKE_DIR:-$REPO/$LA_DIR/shakedown}
GEN_DIR=${GEN_DIR:-$REPO/$LA_DIR/gen}
STAGES=${STAGES:-"ref teacher dose lines"}
BASES=$LA_STRENGTH_BASES; GAMES=$LA_STRENGTH_GAMES; GPP=$LA_STRENGTH_GPP
WORKERS=${WORKERS:-24}; PORT=${PORT:-50336}; SERVERS=0
PAIRS=$LA_SCHEDULE
JAR=${JAR:-$REPO/$LA_JAR}; JAR_SHA=${JAR_SHA:-$LA_JAR_SHA}
TEACHER=${TEACHER:-$LA_TEACHER}; TTAG=$LA_TEACHER_TAG
REFERENCE=${REFERENCE:-$LA_REFERENCE}; RTAG=$LA_REFERENCE_TAG
DTAG=$LA_DOSE_TAGS
ABIL=$LA_ABIL
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true"
QUIET_FLAG=(); [[ -n ${QUIET:-} ]] && QUIET_FLAG=(--quiet)
PRODUCTION=1
preflight
$PY scripts/lookahead_reads.py decks --pairs "$PAIRS" >> "$D/queue.log" 2>&1 \
  || { log "the decks are not installed as the pool built them (see $D/queue.log)"; exit 1; }

# ---- the dose: the fit's, as the shakedown read it; only a go is played ----
DOSE_LINES=$($PY scripts/lookahead_reads.py doses --fit "$FIT" --teacher-ckpt "$TEACHER" --gen "$GEN_DIR" \
  --out "$D/doses.json" 2>>"$D/queue.log") \
  || { log "the fit's selection under $FIT does not read as the round's production fit's (see $D/queue.log)"; exit 1; }
read -r KIND TAG REST <<< "$DOSE_LINES"
[[ $TAG == "$DTAG" && $(wc -l <<< "$DOSE_LINES") -eq 1 ]] \
  || { log "the fit's doses do not read as the one dose $DTAG's: $DOSE_LINES"; exit 1; }
if [[ $KIND == dropped ]]; then
  # line 2 ended the round before any shakedown (the chain runs none on a dropped dose): said from the fit's
  # selection, with no shakedown asked for
  rm -f "$D/lines.json"
  log "line 2: $DTAG was dropped at the fit's selection ($REST): the round ended there, and no strength read is played"
  exit 0
fi
OUTCOMES=$($PY scripts/lookahead_reads.py shakedown-check --shake "$SHAKE_DIR" --doses "$D/doses.json" \
  --teacher-ckpt "$TEACHER" 2>>"$D/queue.log") \
  || { log "the shakedown in $SHAKE_DIR is not done on this dose (see $D/queue.log)"; exit 1; }
read -r KIND TAG REST <<< "$OUTCOMES"
[[ $TAG == "$DTAG" && $(wc -l <<< "$OUTCOMES") -eq 1 ]] \
  || { log "the shakedown's outcome does not read as the one dose $DTAG's: $OUTCOMES"; exit 1; }
case $KIND in
  go) DOSE_CKPT=$REST ;;
  stopped)
    rm -f "$D/lines.json"
    log "line 3: $DTAG stopped at its shakedown ($REST): the round ended there, and no strength read is played"
    exit 0 ;;
  *) log "the shakedown's outcome does not read on a dose the fit serves: $OUTCOMES"; exit 1 ;;
esac
[[ -f $DOSE_CKPT ]] || { log "the dose's checkpoint $DOSE_CKPT is not a file"; exit 1; }

plain() {  # plain TAG CKPT ROLE BASE: network alone on the schedule, under its own manifest, resumed at the game
  local key=$D/$1-$4
  write_manifest "$key.manifest.json" strength "$3" "$PAIRS" "$4" "$GAMES" "$GPP" "$2" "$ABIL" "" "--abilities $ABIL --no-carry"
  run_read "$key" "$LA_READ_NAME$1-${4: -2}" "$4" "$2" "$key.manifest.json" 0 --games "$GAMES" --games-per-pair "$GPP" \
    --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PAIRS" "--server-args=--abilities $ABIL --no-carry"
}

log "round 2 reads: $DTAG ($DOSE_CKPT), $TTAG ($TEACHER), $RTAG ($REFERENCE); seed bases $BASES; stages '$STAGES'"
for s in $STAGES; do
  stop_check "stage $s"
  case "$s" in
    ref|teacher|dose)
      # the lines are of the arms as they stood: withdrawn before an arm is played
      rm -f "$D/lines.json" || { log "the old lines cannot be removed"; exit 1; }
      case "$s" in
        ref) for b in $BASES; do plain "$RTAG" "$REFERENCE" reference "$b"; done ;;
        teacher) for b in $BASES; do plain "$TTAG" "$TEACHER" teacher "$b"; done ;;
        dose) for b in $BASES; do plain "$DTAG" "$DOSE_CKPT" dose "$b"; done ;;
      esac ;;
    lines)
      rc=0
      $PY scripts/lookahead_reads.py round2-lines --reads "$D" --shake "$SHAKE_DIR" --fit "$FIT" --gen "$GEN_DIR" \
        --out "$D/lines.json" > "$D/lines.txt" 2>&1 || rc=$?
      tee -a "$D/queue.log" < "$D/lines.txt"
      if [[ $rc -eq 4 && -f "$D/lines.json" ]]; then
        log "lines: the lines are written, and a read beside them did not read (see $D/lines.txt); a relaunch reads it again"
        exit 4
      fi
      if [[ $rc -ne 0 ]]; then
        rm -f "$D/lines.json"
        log "lines: the lines did not read from their evidence (rc $rc; see $D/lines.txt)"
        [[ $rc -eq 4 ]] && exit 4
        exit 1
      fi ;;
    *) log "unknown stage $s"; exit 2 ;;
  esac
done
log "round 2 reads done"
