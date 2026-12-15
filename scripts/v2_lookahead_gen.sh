#!/usr/bin/env bash
# THE LOOKAHEAD PILOT'S GENERATION (docs/design/v2-lookahead-pilot.md, "The games" and line 1; arm
# docs/data/arms/v2-lookahead-pilot.yaml). In order:
#   search  big-run/iter-405 with lookahead on priority options only, greedy, without the carry, against the
#           plain heuristic: 500 matchups off the evaluation schedule (scripts/lookahead_pairs.py), five games a
#           matchup in each seat (2,500 a seat), labels on, census and obs on. These are the fit's searched games;
#           the loader reads them from the workers' files (anvil.training.lookahead_join), so nothing is ingested.
#   plain   the same 5,000 games without lookahead, on the same seeds and matchups, for the lift alone.
#   reads   the lift (line 1), paired by game, by-game and matchup-clustered errors; on the second tranche also
#           the lift pooled with the generation's; the allocation's weighted recall (under 80% is talked over).
# Before a server starts, the stage is resolved against the arm file's seed manifest (scripts/lookahead_reads.py
# manifest, recipe_problems): on gen and t2 the teacher by content, the stage's own pairs file and seed base, the
# counts, the merged ability table, the search flags exactly, the serving flags, the JVM options with the census
# cap, the workers and servers, the GPU yield off, and the jar with its frozen commit, which preflight checks
# against the jar's .commit file and the clean fork checkout. Only TRANCHE=smoke may play elsewhere.
# The harness's GPU yield is off (final_read --no-yield-gpu): another job may hold the GPU, and a yield would void
# games that are training data. Any GPU-yield void in an arm stops the driver (exit 1) for reconciling by hand.
# Each arm is checked before it is marked done (scripts/lookahead_reads.py verify): every run manifest, every
# worker's command, every server segment and the fleet's size, every search row (no answer stage, option identity
# with no scan mismatch), and a streamed file-level reconciliation: every game of the range finished by exactly one
# invocation whose outcome is the merged record's, each game that ran to its end with a complete observation frame,
# a census opened and closed, and search or allocation rows, and each invocation's leak tally over exactly its
# search rows; written to <stage>.verify.json. Missing evidence refuses the arm. Its completion record
# (<stage>.done.json) binds the manifest's digest, the checkpoint's, the queue, both run ids, the arm's role and the
# verify report, and is checked on every reuse.
# The census's per-game byte cap is raised to 256 MiB (-Danvil.census.rawcap; the fork's default of 16 MiB cut six
# searched games of the 12-05 read): the cap only stops the census writing, after the loop check, so the games are
# unchanged. Each arm resumes at the game (scripts/final_read.py --resume: the read's identity is bound to its queue;
# no recovery runs while an earlier writer of the queue is alive; an unfinished invocation is moved out of the run
# whole, with the run's merged outcome files, and its games play again).
# The second tranche (TRANCHE=t2) runs only on the generation's near miss, checked before it plays; it prints its
# own lift with no line, and the pooled lift decides (line 1).
# Exit codes are scripts/v2_lookahead_lib.sh's: 0 done (an unconfirmed lift included), 1 a failure or a run to
# reconcile by hand, 3 stopped (a STOP in $D between stages or one that reached a read; a pause only when
# `anvil.runs pause` wrote it, else anvil.runs records the run failed), 4 a report that did not read. The same
# command resumes after 3 and 4.
# Launch (the generation; then, only if line 1 reads a near miss, the second tranche):
#   uv run python -m anvil.runs launch --name la-gen --dir data/runs/lookahead-pilot/gen \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/lagen*' --stall-min 120 --resume-on-gone \
#     -- env TRANCHE=gen bash scripts/v2_lookahead_gen.sh
#   uv run python -m anvil.runs launch --name la-t2 --dir data/runs/lookahead-pilot/t2 \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/lat2*' --stall-min 120 --resume-on-gone \
#     -- env TRANCHE=t2 bash scripts/v2_lookahead_gen.sh
#   The --watch glob lets `anvil.runs pause` write STOP into the live arms, so a pause drains at the game.
#   env: TRANCHE (gen | t2 | smoke), STAGES ("search plain reads"), and for a smoke PAIRS, SEED, OUT_DIR, NAME,
#   GAMES (a seat), GPP, WORKERS, SERVERS, PORT, QUIET=1, ALLOW_FORK_HEAD; JAR, CKPT, ABIL, RAWCAP.
# A launch writes in its own round alone: an OUT_DIR (or CHAIN_DIR) in another round's directory and a NAME under
# another round's prefix are refused (exit 2) before the directory is made (lib: fence_round). A smoke's reads
# are named by the round's own smoke prefix (the pilot's lasmoke; another arm's `seeds.names.smoke`).
# Another round of the recipe is its arm file's to say: with LOOKAHEAD_ARM=<arm> in the environment, every
# default below (the directory, the reads' name, the pairs file and seed base, the counts, the jar, the
# teacher, the ability table, the search flags, the census cap) is read from that arm's `seeds` block
# (scripts/lookahead_reads.py round-env), and the manifest is checked against that arm file. Unset, this is
# the pilot's generation as it ran. The second round (docs/design/v2-lookahead-round2.md) is played by its
# chain, scripts/v2_lookahead_round2.sh; it has no second tranche, so TRANCHE=t2 is refused there.
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
TRANCHE=${TRANCHE:-gen}
PY=${PY:-"uv run python"}
DEF_DIR=data/runs/lookahead-pilot; DEF_GEN_NAME=lagen; DEF_T2_NAME=lat2; DEF_GEN_SEED=20270501
DEF_SMOKE_NAME=lasmoke
DEF_GEN_PAIRS=data/pool/lookahead-pilot/pairs-gen-20270501.txt
DEF_T2_PAIRS=data/pool/lookahead-pilot/pairs-t2-20270502.txt; DEF_T2_SEED=20270502
DEF_GAMES=2500; DEF_GPP=5; DEF_WORKERS=24; DEF_SERVERS=0
DEF_JAR=data/runs/optid-proof-20261213/forge-optid-a56adb3c27.jar
DEF_JAR_SHA=cb9b6c55555a6a32988c6e31ed91ae6b850db5c4f434f7f3c81904f5b4693277
DEF_CKPT=data/training/big-run/iter-405/train/last.pt
DEF_ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
SEARCH="-search -searchrate 1 -searchrolls 2 -searchact 0.10 -searchtemp 0.025 -searchalloc 0.01855 -searchfloor 0.1"
DEF_RAWCAP=268435456
if [[ -n ${LOOKAHEAD_ARM:-} ]]; then
  # the selected arm's round, in place of the pilot's values above
  export LOOKAHEAD_ARM
  ROUND_ENV=$($PY scripts/lookahead_reads.py round-env) \
    || { echo "the round of LOOKAHEAD_ARM=$LOOKAHEAD_ARM does not read"; exit 1; }
  eval "$ROUND_ENV"
  DEF_DIR=$LA_DIR; DEF_GEN_NAME=$LA_GEN_NAME; DEF_T2_NAME=$LA_T2_NAME; DEF_GEN_SEED=$LA_GEN_SEED
  DEF_SMOKE_NAME=${LA_SMOKE_NAME:-}   # the round's own (seeds.names.smoke): no two rounds' smokes share a queue
  DEF_GEN_PAIRS=$LA_GEN_PAIRS; DEF_T2_PAIRS=$LA_T2_PAIRS; DEF_T2_SEED=$LA_T2_SEED
  DEF_GAMES=$LA_GEN_GAMES; DEF_GPP=$LA_GEN_GPP
  DEF_WORKERS=${LA_GEN_WORKERS:-$DEF_WORKERS}; DEF_SERVERS=${LA_GEN_SERVERS:-$DEF_SERVERS}
  DEF_JAR=$LA_JAR; DEF_JAR_SHA=$LA_JAR_SHA; DEF_CKPT=$LA_TEACHER; DEF_ABIL=$LA_ABIL; SEARCH=$LA_SEARCH
  DEF_RAWCAP=$LA_RAWCAP
fi
ARM_FILE=docs/data/arms/${LOOKAHEAD_ARM:-v2-lookahead-pilot}.yaml
case "$TRANCHE" in
  gen) DEF_PAIRS=$DEF_GEN_PAIRS; DEF_SEED=$DEF_GEN_SEED; DEF_NAME=$DEF_GEN_NAME ;;
  t2) DEF_PAIRS=$DEF_T2_PAIRS; DEF_SEED=$DEF_T2_SEED; DEF_NAME=$DEF_T2_NAME
      [[ -n $DEF_T2_SEED ]] || { echo "TRANCHE=t2: the round of $ARM_FILE has no second tranche"; exit 2; } ;;
  smoke) DEF_PAIRS=""; DEF_SEED=""; DEF_NAME=$DEF_SMOKE_NAME
         [[ -n ${NAME:-$DEF_NAME} ]] || { echo "TRANCHE=smoke: the round of $ARM_FILE names no smoke prefix (seeds.names.smoke): set NAME"; exit 2; } ;;
  *) echo "TRANCHE=$TRANCHE is not gen, t2 or smoke"; exit 2 ;;
esac
PRODUCTION=1; [[ $TRANCHE == smoke ]] && PRODUCTION=
PAIRS=${PAIRS:-$DEF_PAIRS}; SEED=${SEED:-$DEF_SEED}
[[ -n $PAIRS && -n $SEED ]] || { echo "TRANCHE=$TRANCHE names no pairs file and seed: set PAIRS and SEED"; exit 2; }
D=${OUT_DIR:-$REPO/$DEF_DIR/$TRANCHE}
NAME=${NAME:-$DEF_NAME}   # the two reads are ${NAME}s (searched) and ${NAME}p (plain)
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
fence_round "$D" "${CHAIN_DIR:-}" -- "$NAME"   # before the directory is made: another round's is never written
mkdir -p "$D"
GAMES=${GAMES:-$DEF_GAMES}; GPP=${GPP:-$DEF_GPP}; WORKERS=${WORKERS:-$DEF_WORKERS}; SERVERS=${SERVERS:-$DEF_SERVERS}
PORT=${PORT:-50330}
JAR=${JAR:-$REPO/$DEF_JAR}
JAR_SHA=${JAR_SHA:-$DEF_JAR_SHA}
CKPT=${CKPT:-$DEF_CKPT}
ABIL=${ABIL:-$DEF_ABIL}
SERVER_ARGS="--abilities $ABIL --no-carry"
RAWCAP=${RAWCAP:-$DEF_RAWCAP}
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true -Danvil.census.rawcap=$RAWCAP"
STAGES=${STAGES:-"search plain reads"}
GEN_DIR=${GEN_DIR:-$REPO/$DEF_DIR/gen}  # the generation's, pooled with on the second tranche
GEN_NAME=${GEN_NAME:-$DEF_GEN_NAME}
GEN_SEED=$DEF_GEN_SEED
QUIET_FLAG=(); [[ -n ${QUIET:-} ]] && QUIET_FLAG=(--quiet)

# ---- preflight: the jar, the fork checkout, the pairs, the decks, the manifest ----
preflight
case $PAIRS in
  *data/pool/lookahead-pilot/*)
    $PY scripts/lookahead_pairs.py --check >> "$D/queue.log" 2>&1 || { log "the pairs files differ from their rebuild"; exit 1; } ;;
esac
$PY scripts/lookahead_reads.py decks --pairs "$PAIRS" >> "$D/queue.log" 2>&1 \
  || { log "the decks are not installed as the pool built them (see $D/queue.log)"; exit 1; }
write_manifest "$D/manifest.json" "$TRANCHE" teacher "$PAIRS" "$SEED" "$GAMES" "$GPP" "$CKPT" "$ABIL" "$SEARCH" "$SERVER_ARGS"
# the searched arm asks the server's allocation head: a checkpoint without the allocation's fit is declined
# there, and the arm would fail its check only after its games were played
if [[ " $STAGES " == *" search "* && ! -f "$D/search.done" ]]; then
  $PY scripts/lookahead_reads.py alloc-check --ckpt "$CKPT" "--search-flags=$SEARCH" >> "$D/queue.log" 2>&1 \
    || { log "the checkpoint $CKPT cannot serve the allocation the search flags name (see $D/queue.log): nothing is played"; exit 1; }
fi

# the second tranche runs on the generation's near miss alone, read on the generation's verified arms
gen_arms_done() {
  done_for "$GEN_DIR/search" "$CKPT" "${GEN_NAME}s" searched "$GEN_DIR/manifest.json" \
    && done_for "$GEN_DIR/plain" "$CKPT" "${GEN_NAME}p" plain "$GEN_DIR/manifest.json"
}
if [[ $TRANCHE == t2 ]]; then
  [[ $($PY -c 'import json,sys; m=json.load(open(sys.argv[1])); print(m["tranche"], m["seed_base"])' "$GEN_DIR/manifest.json" 2>/dev/null) == "gen $GEN_SEED" ]] \
    || { log "t2: $GEN_DIR is not the generation's (its manifest)"; exit 1; }
  gen_arms_done || { log "t2: the generation's arms are not both done"; exit 1; }
  $PY scripts/lookahead_reads.py done-digests --dir "$GEN_DIR" >> "$D/queue.log" 2>&1 || { log "t2: the generation's reads are not done (or its DONE does not match its digests)"; exit 1; }
  [[ $($PY -c 'import json,sys; print(json.load(open(sys.argv[1])).get("line"))' "$GEN_DIR/lift.json" 2>/dev/null) == near-miss ]] \
    || { log "t2: the generation's lift is not a near miss (line 1): the second tranche is not run"; exit 1; }
fi
log "generation: tranche=$TRANCHE pairs=$PAIRS seed=$SEED games=$GAMES/seat gpp=$GPP workers=$WORKERS stages='$STAGES'"

# arm STAGE NAME SEARCH [final_read flags]: one read of both seats, resumed at the game, checked, marked done
arm() {
  local stage=$1 name=$2 search=$3; shift 3
  run_read "$D/$stage" "$name" "$SEED" "$CKPT" "$D/manifest.json" "$search" --games "$GAMES" --games-per-pair "$GPP" \
    --workers "$WORKERS" --port "$PORT" --servers "$SERVERS" --pairs-file "$PAIRS" "--server-args=$SERVER_ARGS" "$@"
}

for s in $STAGES; do
  stop_check "stage $s"
  case "$s" in
    search) arm search "${NAME}s" 1 --labels "--forge-args=$SEARCH" ;;
    plain) arm plain "${NAME}p" 0 ;;
    reads)
      { done_for "$D/search" "$CKPT" "${NAME}s" searched "$D/manifest.json" \
          && done_for "$D/plain" "$CKPT" "${NAME}p" plain "$D/manifest.json"; } \
        || { log "reads: the arms are not both done"; exit 1; }
      rm -f "$D/DONE" || { log "the old DONE cannot be removed"; exit 1; }
      bad=0
      S=$(cat "$D/search.done") && P=$(cat "$D/plain.done") || { log "reads: the markers cannot be read"; exit 1; }
      if [[ $TRANCHE == t2 ]]; then
        # the second tranche's own lift is printed and decides nothing: only the pooled read does (line 1)
        $PY scripts/lookahead_reads.py paired --a "$S" --b "$P" --bases "$SEED" --line none \
          --title "the lift, the second tranche alone (no line)" --out "$D/lift.json" > "$D/lift.txt" 2>&1 || bad=1
        if gen_arms_done; then
          $PY scripts/lookahead_reads.py paired --a "$(cat "$GEN_DIR/search.done"),$S" --b "$(cat "$GEN_DIR/plain.done"),$P" \
            --bases "$GEN_SEED,$SEED" --line lift --pooled --title "the lift, the generation and the second tranche pooled" \
            --out "$D/lift-pooled.json" >> "$D/lift.txt" 2>&1 || bad=1
        else
          log "reads: no generation arms under $GEN_DIR to pool with"; bad=1
        fi
      else
        $PY scripts/lookahead_reads.py paired --a "$S" --b "$P" --bases "$SEED" --line lift \
          --title "the lift, tranche $TRANCHE" --out "$D/lift.json" > "$D/lift.txt" 2>&1 || bad=1
      fi
      $PY scripts/lookahead_reads.py recall --runs "$S" --out "$D/recall.json" > "$D/recall.txt" 2>&1 || bad=1
      cat "$D/lift.txt" "$D/recall.txt" | tee -a "$D/queue.log"
      [[ $bad -eq 0 ]] || { log "a report did not read; the arms are on disk, relaunch for the reports"; exit 4; }
      # the tranche's completion: the digests of what it read, published atomically
      {
        for f in manifest.json search.done.json plain.done.json lift.json recall.json \
                 $([[ $TRANCHE == t2 ]] && echo lift-pooled.json); do
          h=$(sha_of "$D/$f") || exit 1
          echo "$f $h"
        done
      } > "$D/DONE.tmp" && mv "$D/DONE.tmp" "$D/DONE" || { log "DONE could not be written"; exit 1; } ;;
    *) log "unknown stage $s"; exit 2 ;;
  esac
done
log "generation done"
