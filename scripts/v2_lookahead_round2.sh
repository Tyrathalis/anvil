#!/usr/bin/env bash
# THE LOOKAHEAD PILOT'S SECOND ROUND, ONE CHAIN (docs/design/v2-lookahead-round2.md; arm
# docs/data/arms/v2-lookahead-round2.yaml; registry O-089). The first round's served network, la-T05, is the
# teacher; the recipe is the pilot's, and every value of the round is the arm file's `seeds` (LOOKAHEAD_ARM,
# which this chain exports as v2-lookahead-round2 unless it is given; scripts/lookahead_reads.py round-env).
# In order, each stage skipped when its evidence already stands and reads:
#   generation  scripts/v2_lookahead_gen.sh: la-T05 with lookahead and without it on the round's 500 matchups,
#               the lift and the allocation's recall (<dir>/gen).
#   line 1      the lift's by-game t under 1: unconfirmed, nothing is fitted, the round stops. There is no second
#               tranche. (lookahead_reads.py lift-state, from the generation's completion.)
#   fit         scripts/lookahead_fit_grid.py with --teacher la-T05, the round's one dose and one rate, on the
#               searched runs line 1 names (<dir>/fit).
#   line 2      the checkpoint rule picked step zero (the selection dropped the dose): the round stops with that
#               said. (lookahead_reads.py fit-report, written to <dir>/fit-report.json.)
#   shakedown   scripts/v2_lookahead_shakedown.sh: la-R2 and la-T05 on the shakedown's seeds (<dir>/shakedown).
#   line 3      a stop is a stop: the round ends with it. (lookahead_reads.py shakedown-check.)
#   reads       scripts/v2_lookahead_round2_reads.sh: iter-405, la-T05 and la-R2 at the two strength bases, the
#               paired reads, and lines 4 to 6 (<dir>/reads/lines.json).
# Every decision is read from evidence a check recomputes, never from a file a stage wrote about itself: the
# lift from the generation's arms, the dose from the fit's contract and selection, the shakedown's verdict from
# its completion, the lines from all of them. A stage that is already done is not run again (its check passes),
# so the same command resumes after a kill, a pause or a failure. A relaunch of a finished round plays and fits
# nothing: it reads the lines again from the same evidence, writes the same reports and exits as it did. The
# stages write only under the round's own directory and its own runs
# (data/runs/l2*); the pilot's evidence is read (the teacher, and the first step's arms for the pooled read)
# and never written.
# Exit codes, the drivers' own (scripts/v2_lookahead_lib.sh): 0 the round is done, which is lines 4 to 6 read or
# the round ended at one of lines 1 to 3 (a stop at a line is a result: it is logged in one sentence that names
# the line, and <dir>/OUTCOME holds that sentence or the lines' verdict); 1 a check or a stage failed, or a
# run needs reconciling by hand; 2 a usage error; 3 the round stopped at a STOP (`anvil.runs pause`; no OUTCOME
# is written, and the log names the stage); 4 a report did not read (a relaunch recomputes it; when lines.json
# is written the lines stand and only a read beside them is missing). anvil.runs records exit 0 as `done`, a
# stop at a line included, and any nonzero exit as `failed` unless `anvil.runs pause` asked for the stop, when
# it records `paused`: after `done`, <dir>/OUTCOME says how the round ended.
# The allocation's recall has no line and stops nothing: the log prints it at the round's tau (the arm file's
# `-searchalloc`, the teacher's own threshold) beside the first step's at its tau when the generation's reads
# finish, each with the share of its candidate windows that was searched and its weighted positive rate. The
# first step's lift is logged beside line 1 whichever way line 1 reads.
# A pause: `anvil.runs pause --name la-round2` writes STOP in the round's directory and in the watched runs.
# The drivers stop at it between reads (CHAIN_DIR), a live read drains at the game, and the fit, which reads
# STOP in its own directory, is sent one by this chain. `anvil.runs relaunch --name la-round2` resumes.
# Launch (the box quiet, the fork checkout at the jar's commit and clean):
#   uv run python -m anvil.runs launch --name la-round2 --dir data/runs/lookahead-round2 --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/l2*' --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_lookahead_round2.sh
#   env: QUIET=1 (the drivers'); FIT_DEVICE (cuda; the fit's --device); POLL (seconds between looks for a STOP
#   while the fit runs, 15). The worker and server counts and the port are the arm file's and the drivers' own:
#   WORKERS, SERVERS and PORT of this chain's environment reach no driver.
set -u -o pipefail
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
export LOOKAHEAD_ARM=${LOOKAHEAD_ARM:-v2-lookahead-round2}
PY=${PY:-"uv run python"}
ROUND_ENV=$($PY scripts/lookahead_reads.py round-env) \
  || { echo "the round of LOOKAHEAD_ARM=$LOOKAHEAD_ARM does not read"; exit 1; }
eval "$ROUND_ENV"
[[ -n ${LA_REFERENCE:-} && -n ${LA_DOSE_TAGS:-} && ${LA_DOSE_TAGS:-} != *" "* && -z ${LA_T2_SEED:-} ]] \
  || { echo "$LOOKAHEAD_ARM is not a second step (one dose, a reference beside the teacher, no second tranche)"; exit 2; }
D=$REPO/$LA_DIR; mkdir -p "$D"
GEN=$D/gen; FIT=$D/fit; SHAKE=$D/shakedown; READS=$D/reads
TEACHER=$LA_TEACHER; DTAG=$LA_DOSE_TAGS; TTAG=$LA_TEACHER_TAG
export CHAIN_DIR=$D   # the drivers stop at a STOP here as at one in their own directory
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
# a driver takes the round from the arm file alone: no override of this chain's environment reaches one
DRIVER=(env -u STAGES -u OUT_DIR -u NAME -u SEED -u PAIRS -u GAMES -u GPP -u CKPT -u ABIL -u RAWCAP -u JAR -u JAR_SHA
        -u GEN_DIR -u GEN_NAME -u T2_DIR -u FIT -u SHAKE_DIR -u TEACHER -u REFERENCE -u TRANCHE
        -u WORKERS -u SERVERS -u PORT)
jget() { $PY -c 'import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2]); print("" if v is None else v)' "$1" "$2"; }
field() { sed -n "s/^$2 //p" "$1" | head -1; }   # field FILE KEY: the rest of the report's line `KEY ...`

# line_stop N SENTENCE: the round ended at line N, which is a result: one sentence in the log and in OUTCOME, exit 0
line_stop() {
  stop_check "line $1's outcome"   # a STOP that arrived since the last look: the round is paused, not ended
  log "line $1: $2"
  echo "$(date -Iseconds) line $1: $2" > "$D/OUTCOME.tmp" && mv "$D/OUTCOME.tmp" "$D/OUTCOME" \
    || { log "OUTCOME could not be written"; exit 1; }
  log "round 2 done: it ended at line $1"
  exit 0
}
# stage NAME RC: a driver's exit, passed on (2 a usage error, 3 a STOP, 4 a report, anything else a failure)
stage_rc() {
  case $2 in
    0) ;;
    2) log "$1 refused its launch (a usage error, exit 2; see its output)"; exit 2 ;;
    3) log "$1 stopped at a STOP (exit 3); the same command resumes"; exit 3 ;;
    4) log "$1: a report did not read (exit 4); the same command reads it again"; exit 4 ;;
    *) log "$1 FAILED (rc $2; see its queue.log)"; exit 1 ;;
  esac
}

stop_check "the round"
rm -f "$D/OUTCOME" || { log "the old OUTCOME cannot be removed"; exit 1; }
log "round 2 ($LOOKAHEAD_ARM): teacher $TTAG ($TEACHER), dose $DTAG, in $D"
# ---- before anything plays: the checkpoints by content, the schedule's decks, the first step's arms ----
[[ $(sha_of "$TEACHER") == "$LA_TEACHER_SHA" ]] || { log "the teacher $TEACHER is not the checkpoint the arm file freezes"; exit 1; }
[[ $(sha_of "$LA_REFERENCE") == "$LA_REFERENCE_SHA" ]] || { log "the reference $LA_REFERENCE is not the checkpoint the arm file freezes"; exit 1; }
$PY scripts/lookahead_reads.py decks --pairs "$LA_SCHEDULE" >> "$D/queue.log" 2>&1 \
  || { log "the schedule's decks are not installed as the pool built them (see $D/queue.log)"; exit 1; }
if ! $PY scripts/lookahead_reads.py first-step-check >> "$D/queue.log" 2>&1; then
  # the pooled read decides nothing, so it holds the round only while nothing has been played
  [[ -f $GEN/search.start ]] \
    || { log "the first step's arms do not read for the pooled read (see $D/queue.log): nothing is played"; exit 1; }
  log "the first step's arms do not read for the pooled read (see $D/queue.log): the round goes on, and that read will be reported not read"
fi

# ---- the generation, and line 1 ----
lift_reads() { $PY scripts/lookahead_reads.py lift-state --gen "$GEN" --out "$D/lift-state.json" > "$D/lift-state.txt" 2>> "$D/queue.log"; }
if [[ -f $GEN/DONE ]] && lift_reads; then
  log "generation: done already ($GEN/DONE stands and reads)"
else
  log "generation: scripts/v2_lookahead_gen.sh"
  rc=0; "${DRIVER[@]}" TRANCHE=gen bash scripts/v2_lookahead_gen.sh || rc=$?
  stage_rc generation $rc
  lift_reads || { log "line 1 did not read from the generation's completion (see $D/queue.log)"; exit 4; }
fi
STATE=$(field "$D/lift-state.txt" state); SAY=$(field "$D/lift-state.txt" say)
RECALL=$(field "$D/lift-state.txt" recall); [[ -z $RECALL ]] || log "recall (no line): $RECALL"
# the first step's lift, beside line 1 whichever way it reads (one read of each does not say the lift shrank)
BESIDE=$(field "$D/lift-state.txt" beside); [[ -z $BESIDE ]] || log "beside line 1: $BESIDE"
case $STATE in
  confirmed) log "$SAY; the fit runs" ;;
  unconfirmed) line_stop 1 "${SAY#line 1: }, and the round stops there" ;;
  *) log "line 1 reads '$STATE', which a round with no second tranche cannot"; exit 1 ;;
esac
SEARCHED=$(field "$D/lift-state.txt" searched)
[[ -n $SEARCHED ]] || { log "line 1 names no searched runs to fit on"; exit 1; }
stop_check "the fit"

# ---- the fit, and line 2 ----
dose_reads() {
  $PY scripts/lookahead_reads.py doses --fit "$FIT" --teacher-ckpt "$TEACHER" --gen "$GEN" --out "$D/doses.json" \
    > "$D/doses.txt" 2>> "$D/queue.log"
}
# a STOP in the fit's directory with none in the round's is a stale one this chain sent
rm -f "$FIT/STOP" || { log "the stale $FIT/STOP cannot be removed"; exit 1; }
if [[ -f $FIT/manifest.json ]] && dose_reads; then
  log "fit: done already (the selection under $FIT stands and reads)"
else
  log "fit: scripts/lookahead_fit_grid.py, dose $LA_FIT_DOSES, rate $LA_FIT_LRS, $LA_FIT_STEPS steps, on $SEARCHED"
  $PY scripts/lookahead_fit_grid.py --teacher "$TEACHER" --abilities "$LA_ABIL" --doses "$LA_FIT_DOSES" --lrs "$LA_FIT_LRS" \
    --steps "$LA_FIT_STEPS" --save-every "$LA_FIT_SAVE_EVERY" --warmup "$LA_FIT_WARMUP" --batch "$LA_FIT_BATCH" \
    --device "${FIT_DEVICE:-cuda}" --runs "$SEARCHED" --out "$FIT" >> "$D/fit.log" 2>&1 &
  GRID=$!; SIGNALLED=
  trap 'SIGNALLED=1; kill "$GRID" 2>/dev/null' TERM INT
  # the fit reads STOP in its own directory: a pause of the round is passed on to it. The sleep between looks
  # is waited on in the background, so a signal to this chain alone reaches the fit at once and not at the
  # sleep's end.
  while kill -0 "$GRID" 2>/dev/null && [[ -z $SIGNALLED ]]; do
    if [[ -f $D/STOP && -d $FIT && ! -f $FIT/STOP ]]; then
      echo "sent by scripts/v2_lookahead_round2.sh $(date -Iseconds)" > "$FIT/STOP" && log "fit: the round's STOP is passed on to $FIT"
    fi
    sleep "${POLL:-15}" & NAP=$!
    wait "$NAP" 2>/dev/null; kill "$NAP" 2>/dev/null
  done
  rc=0; wait "$GRID" || rc=$?
  # a wait that a second signal cut short returns with the fit still stopping: wait for it to end
  while kill -0 "$GRID" 2>/dev/null; do rc=0; wait "$GRID" || rc=$?; done
  trap - TERM INT
  # a signalled chain stops here whatever the fit made of the signal; the same command resumes
  [[ -z $SIGNALLED ]] || { log "fit: this chain was sent a signal and passed it on to the fit (the fit ended rc $rc); the chain stops (exit 1)"; exit 1; }
  [[ $rc -eq 0 ]] || { log "fit FAILED (rc $rc; see $D/fit.log)"; exit 1; }
  if [[ $(jget "$FIT/manifest.json" state) != finished ]]; then
    log "fit stopped at a STOP before it finished (exit 3); the same command resumes"; exit 3
  fi
  dose_reads || { log "the fit's selection under $FIT does not read as the round's production fit's (see $D/queue.log)"; exit 4; }
fi
$PY scripts/lookahead_reads.py fit-report --fit "$FIT" --gen "$GEN" --out "$D/fit-report.json" > "$D/fit-report.txt" 2>> "$D/queue.log" \
  || { log "line 2 did not read from the fit's selection (see $D/queue.log)"; exit 4; }
tee -a "$D/queue.log" < "$D/fit-report.txt"
SAY=$(field "$D/fit-report.txt" say)
if grep -q "^dropped $DTAG " "$D/fit-report.txt"; then
  line_stop 2 "${SAY#line 2: }"
fi
grep -q "^read $DTAG " "$D/fit-report.txt" || { log "line 2 does not read as $DTAG's: $(head -1 "$D/fit-report.txt")"; exit 1; }
stop_check "the shakedown"

# ---- the shakedown, and line 3 ----
shake_reads() {
  $PY scripts/lookahead_reads.py shakedown-check --shake "$SHAKE" --doses "$D/doses.json" --teacher-ckpt "$TEACHER" \
    > "$D/shakedown.txt" 2>> "$D/queue.log"
}
if [[ -f $SHAKE/DONE ]] && shake_reads; then
  log "shakedown: done already ($SHAKE/DONE stands and reads)"
else
  log "shakedown: scripts/v2_lookahead_shakedown.sh"
  rc=0; "${DRIVER[@]}" bash scripts/v2_lookahead_shakedown.sh || rc=$?
  stage_rc shakedown $rc
  shake_reads || { log "line 3 did not read from the shakedown's completion (see $D/queue.log)"; exit 4; }
fi
read -r KIND TAG REST < "$D/shakedown.txt"
[[ $TAG == "$DTAG" && $(wc -l < "$D/shakedown.txt") -eq 1 ]] \
  || { log "the shakedown's outcome does not read as the one dose $DTAG's: $(cat "$D/shakedown.txt")"; exit 1; }
case $KIND in
  go) log "line 3: $DTAG goes on to the strength read ($REST)" ;;
  stopped) line_stop 3 "$DTAG stopped at its shakedown ($REST); a stop is a stop, and the round ends with it" ;;
  *) log "the shakedown's outcome reads '$KIND' after line 2 read a served dose"; exit 1 ;;
esac
stop_check "the strength read"

# ---- the strength read, and lines 4 to 6 ----
log "reads: scripts/v2_lookahead_round2_reads.sh"
rc=0; "${DRIVER[@]}" bash scripts/v2_lookahead_round2_reads.sh || rc=$?
if [[ $rc -eq 0 || $rc -eq 4 ]] && [[ -f $READS/lines.json ]]; then
  stop_check "the round's outcome"   # a STOP that arrived during the reads: the round is paused, not ended
  # the verdict's sentence, from the lines themselves and not from a line of the read's output
  SAY=$(jget "$READS/lines.json" sentence)
  [[ -n $SAY ]] || { log "$READS/lines.json carries no sentence of its verdict"; exit 1; }
  log "$SAY"
  echo "$(date -Iseconds) $SAY" > "$D/OUTCOME.tmp" && mv "$D/OUTCOME.tmp" "$D/OUTCOME" || { log "OUTCOME could not be written"; exit 1; }
fi
stage_rc reads $rc
[[ -f $READS/lines.json ]] || { log "the strength read ended with no lines (see $READS/queue.log)"; exit 1; }
log "round 2 done"
