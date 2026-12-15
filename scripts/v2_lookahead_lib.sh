# Sourced by the lookahead pilot's drivers (scripts/v2_lookahead_{gen,shakedown,reads}.sh; bash) and the second
# round's (scripts/v2_lookahead_round2{,_reads}.sh). The caller sets D (its output directory), REPO, JAR,
# JAR_SHA, WORKERS, SERVERS, QUIET_FLAG and PY before sourcing, and PRODUCTION=1 for a stage that must play its
# frozen recipe (every stage but a smoke). The arm whose `seeds` freeze the recipe is LOOKAHEAD_ARM's (the
# pilot's when it is unset); lookahead_reads.py reads the same variable, so a driver exports it or leaves it
# unset, and never sets it for one command alone.
#
# Exit codes, which every driver keeps: 0 done (a scientific stop, such as a dose stopped at its shakedown or
# a lift that does not confirm, is done: its report says so); 1 a check or a stage failed, or the run needs
# reconciling by hand (a live earlier writer, a GPU-yield void, evidence missing from an arm); 2 a usage
# error; 3 stopped before the work was finished: a STOP file in $D between stages, or a read that a STOP
# reached with games to play, or one left with an unfinished invocation; 4 a report did not read (the games
# are on disk; a relaunch recomputes it). anvil.runs records any nonzero exit as `failed`, unless `anvil.runs
# pause` asked for the stop, when it records `paused`; exit 3 is a pause only then. Either way the same
# command (or `anvil.runs relaunch`, which removes the STOP files pause wrote) resumes: every stage is marked
# done once.
#
#   fence_round DEST... [-- NAME...]   exit 2 unless every DEST is outside the directory of every round but the
#                         selected one and every NAME under no other round's prefix (lookahead_reads.py fence,
#                         which says what it refused). A driver sources this file and calls it before it makes
#                         its directory or writes its first log line: one round's driver, given another's
#                         OUT_DIR, NAME or CHAIN_DIR, changes nothing of the other's
#   log MSG               a stamped line in $D/queue.log and on stdout
#   stop_check WHERE      exit 3 when $D/STOP stands (anvil.runs pause writes it), naming WHERE it stopped; and
#                         when $CHAIN_DIR/STOP does, for a driver a chain runs (the chain's run directory is
#                         where a pause of the chain writes it)
#   preflight             the jar's hash; the jar's .commit file; the fork checkout at that commit and clean
#                         (the harness stamps run.json's fork_commit and fork_dirty from it, not from the jar).
#                         ALLOW_FORK_HEAD=1 skips the checkout's check on a smoke only
#   sha_of FILE           the file's sha256; fails (status 1) when it cannot be read
#   done_for KEY CKPT NAME ROLE MANIFEST   0 when KEY is done under this manifest, checkpoint, read and role
#                         (lookahead_reads.py done-check: the binding in KEY.done.json still holds); 1 when not
#                         done; exit 1 when a marker stands that does not bind to them
#   mark_done KEY ARMS CKPT NAME ROLE MANIFEST   publish KEY.done.json (the manifest's and checkpoint's
#                         digests, the queue, both run ids, the role, the verify report's digest) and KEY.done,
#                         atomically; exit 1 on any failure
#   run_read KEY NAME BASE CKPT MANIFEST SEARCH [final_read flags]   one read of both seats (scripts/final_read.py
#                         --resume --no-yield-gpu), its run directories (scripts/read_arms.py) and their check
#                         against the manifest (lookahead_reads.py verify: the file-level reconciliation, in
#                         KEY.verify.json), then mark_done
#   write_manifest OUT STAGE ROLE PAIRS BASE GAMES GPP CKPT ABIL SEARCH SERVER_ARGS   a read's manifest, checked
#                         against the arm file (a production stage against its whole recipe), refused when one
#                         already there names another identity

log() { echo "$(date -Iseconds) $*" | tee -a "$D/queue.log"; }

fence_round() {
  local args=() flag=--dest x
  for x in "$@"; do
    if [[ $x == -- ]]; then flag=--name; continue; fi
    [[ -z $x ]] || args+=("$flag" "$x")
  done
  $PY scripts/lookahead_reads.py fence "${args[@]}" \
    || { echo "refused: a destination or a run name of this launch is another round's (see above)" >&2; exit 2; }
}

stop_check() {
  local at
  for at in "$D" ${CHAIN_DIR:+"$CHAIN_DIR"}; do
    if [[ -f "$at/STOP" ]]; then
      log "a STOP stands in $at: stopped before $1 (exit 3; \`anvil.runs relaunch\` or removing it resumes)"
      exit 3
    fi
  done
}

sha_of() {
  local out
  out=$(sha256sum "$1" 2>/dev/null) || return 1
  [[ -n $out ]] || return 1
  echo "${out%% *}"
}

preflight() {
  local got
  got=$(sha_of "$JAR") || { log "the jar $JAR cannot be read"; exit 1; }
  [[ $got == "$JAR_SHA" ]] || { log "jar $JAR is $got, not $JAR_SHA"; exit 1; }
  JAR_COMMIT=$(cat "${JAR%.jar}.commit" 2>/dev/null || echo "")
  [[ -n $JAR_COMMIT ]] || { log "the jar has no ${JAR%.jar}.commit: its engine commit is unknown"; exit 1; }
  FORGE_DIR=${FORGE_DIR:-$HOME/Everything/Projects/forge}
  if [[ -n ${ALLOW_FORK_HEAD:-} && -n ${PRODUCTION:-} ]]; then
    log "ALLOW_FORK_HEAD is for a smoke: a production stage checks the fork checkout"; exit 1
  fi
  local head dirty
  head=$(git -C "$FORGE_DIR" rev-parse HEAD 2>/dev/null || echo "")
  dirty=$(git -C "$FORGE_DIR" status --porcelain 2>/dev/null | head -5)
  if [[ -z ${ALLOW_FORK_HEAD:-} ]]; then
    [[ -n $head && $head == "$JAR_COMMIT"* ]] \
      || { log "$FORGE_DIR is at '$head', the jar is $JAR_COMMIT: run.json would misname the engine"; exit 1; }
    [[ -z $dirty ]] || { log "$FORGE_DIR is not clean (run.json would read fork_dirty): $dirty"; exit 1; }
  fi
}

done_for() {
  local key=$1 ckpt=$2 name=$3 role=$4 manifest=$5 rc=0
  [[ -f "$key.done" ]] || return 1
  $PY scripts/lookahead_reads.py done-check --key "$key" --manifest "$manifest" --ckpt "$ckpt" --name "$name" \
    --role "$role" >> "$D/queue.log" 2>&1 || rc=$?
  case $rc in
    0) return 0 ;;
    2) return 1 ;;
    *) log "$key.done does not bind to this stage (see $D/queue.log): move it aside or use a new directory"; exit 1 ;;
  esac
}

mark_done() {
  local key=$1 arms=$2 ckpt=$3 name=$4 role=$5 manifest=$6
  $PY scripts/lookahead_reads.py done-mark --key "$key" --manifest "$manifest" --ckpt "$ckpt" --name "$name" \
    --role "$role" --runs "$arms" --verify "$key.verify.json" >> "$D/queue.log" 2>&1 \
    || { log "$key: the completion record could not be written (see $D/queue.log)"; exit 1; }
}

run_read() {
  local key=$1 name=$2 base=$3 ckpt=$4 manifest=$5 search=$6; shift 6
  local role=plain; [[ $search -eq 1 ]] && role=searched
  done_for "$key" "$ckpt" "$name" "$role" "$manifest" && return 0
  [[ -f "$ckpt" ]] || { log "$name: no checkpoint $ckpt"; exit 1; }
  stop_check "$name"
  [[ -f "$key.start" ]] || touch "$key.start" || { log "$key.start cannot be written"; exit 1; }
  log "$name: $ckpt at seed base $base"
  local rc=0
  $PY scripts/final_read.py --ckpt "$ckpt" --name "$name" --seed-base "$base" --jar "$JAR" --skip-ante --resume \
    --no-yield-gpu "${QUIET_FLAG[@]}" "$@" >> "$key.log" 2>&1 || rc=$?
  if [[ $rc -eq 3 ]]; then
    log "$name stopped with games to play or an invocation to settle (exit 3; see $key.log); the same command resumes"
    exit 3
  fi
  [[ $rc -eq 0 ]] || { log "$name FAILED (rc $rc; see $key.log; a live writer or a yield void needs a hand)"; exit 1; }
  local arms
  arms=$($PY scripts/read_arms.py --read "$name" --after "$key.start" --seed-base "$base") \
    || { log "$name: its run directories FAILED"; exit 1; }
  local plain=(); [[ $search -eq 0 ]] && plain=(--plain)
  $PY scripts/lookahead_reads.py verify --runs "$arms" "${plain[@]}" --manifest "$manifest" --ckpt "$ckpt" \
    --server-log "data/runs/$name-arm-server.log" --out "$key.verify.json" >> "$D/queue.log" 2>&1 \
    || { log "$name is not its manifest's arm, or its evidence is incomplete (see $key.verify.json): reconcile by hand"; exit 1; }
  mark_done "$key" "$arms" "$ckpt" "$name" "$role" "$manifest"
  log "$name done: $arms"
}

write_manifest() {
  local out=$1 stage=$2 role=$3 pairs=$4 base=$5 games=$6 gpp=$7 ckpt=$8 abil=$9 search=${10} sargs=${11}
  local anvil_commit
  anvil_commit=$(git rev-parse HEAD) || { log "the anvil commit cannot be read"; exit 1; }
  $PY scripts/lookahead_reads.py manifest --out "$out" --frozen "docs/data/arms/${LOOKAHEAD_ARM:-v2-lookahead-pilot}.yaml" \
    --tranche "$stage" --role "$role" --pairs "$pairs" --jar "$JAR" --ckpt "$ckpt" --abilities "$abil" \
    "--search-flags=$search" "--server-args=$sargs" "--jvm-opts=$ANVIL_EXTRA_JVM_OPTS" --fork-commit "$JAR_COMMIT" \
    --anvil-commit "$anvil_commit" --seed-base "$base" --games "$games" --games-per-pair "$gpp" \
    --workers "$WORKERS" --servers "${SERVERS:-0}" --yield-gpu off >> "$D/queue.log" 2>&1 \
    || { log "the manifest $out is refused (see $D/queue.log): the stage is not its recipe"; exit 1; }
}
