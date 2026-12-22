#!/usr/bin/env bash
# Build 1 of M14, the controller step (registry O-096, O-155): the proof of the point a refused action is undone
# from, with a seat played through v2's controller.
#
#   bash scripts/b1_ctl_proof.sh <tag> [games]          games defaults to 240
#
# The jar is data/runs/m14-b1/forge-b1-<tag>.jar (scripts/b1_build.sh); JAR=<path> names another, for a dry run
# of a jar no commit names. Seat 0 is v2's controller with the fork's seeded random answerer (-v2seat random)
# and seat 1 is the heuristic. The seat casts through the engine's own procedure under a mark, and an action
# the engine refuses is undone in the callback that took the mark. Two arms play the same games:
#
#   inject   -Danvil.v2.proof=inject   Every refusal the game brings is undone (the answerer picks without a
#                                      payability test, so most casts are refused). A refusal is forced into
#                                      a third of the marked actions, by a throw or by a cancel in turn, at a
#                                      callback depth that walks from 1 to 12, and another third are refused
#                                      once they have stood, with every cost paid and the action on the stack.
#                                      At every marked action the text dump, the random stream, the loop tables,
#                                      the log, the named statics and the id counters are compared right after
#                                      the undo, and at every fifth (WALK) the whole state is walked and
#                                      compared as well, the view layer and the heuristic's static cache with
#                                      it. A refused continuation is closed, so the play after an undo is never
#                                      the play that was undone. What was refused at each priority ask is
#                                      written to <out>/refused/g<game>.txt.
#   oracle   -Danvil.v2.proof=oracle   The same games with no undo in them. Where the inject arm saw a
#                                      continuation refused, this arm does not play it: the option is closed as
#                                      a refusal closes it and the seat is asked again, so the engine's loop
#                                      runs as it did in the inject arm, with no mark, no play and no undo. An
#                                      action the inject arm saw stand is played with no mark, and a refusal
#                                      there voids the game.
#
# Both arms write frames (-v2frame), as play does: a listing draws ability ids, so the two arms end a game on the
# same id counters only if both list alike. Each arm folds the engine's state digest at every priority ask that
# follows no undone action, so the two digests of a game are equal exactly when the undone actions left nothing
# that any later ask of the game shows. Each arm also writes the id counters and the static counters a game
# ended on (<out>/refused/statics-<arm>/), which shows what an undo left that neither play nor the digest does.
# The bar (scripts/b1_ctl_proof_report.py --require): every game's digest, status and count of asks is the same
# in both arms, and so are its id counters and every static counter both arms list; no undo is unclean and none
# leaves a difference in the whole state; the oracle arm meets no refusal and skips as many attempts as the
# inject arm undid; the inject arm has refusals of the game's own and injects all three kinds, with one injection
# at the least landing at an ask the model answers (a payment's, a cost part's, a target's: O-167); no line of the
# proof fails to parse; and the frame checker finds no problem in either arm's frames, whose undone actions the
# hidden-card tracker was put back after. The chain exits 3 when the bar is missed.
#
# No game is cut by a clock: the draw clock is set far out, so that the box's load decides nothing.
# Launch:
#   uv run python -m anvil.runs launch --name b1-ctl-proof-<tag> --dir data/runs/m14-b1/ctl-proof-<tag> \
#     --watch 'data/runs/cp-<tag>-*' --launched-by '<name> [<ref>]' --stall-min 60 \
#     -- bash scripts/b1_ctl_proof.sh <tag>
set -u
TAG=${1:?usage: b1_ctl_proof.sh <tag> [games]}; GAMES=${2:-240}
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
WT=${WT:-$REPO/../forge-b1}; B1=$REPO/data/runs/m14-b1
OUT=${OUT:-$B1/ctl-proof-$TAG}; mkdir -p "$OUT"
JAR=${JAR:-$B1/forge-b1-$TAG.jar}
PAIRS=${PAIRS:-$REPO/data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt}
WORKERS=${WORKERS:-12}; SEED_BASE=${SEED_BASE:-20261216}; CLOCK=${CLOCK:-36000}; WALK=${WALK:-5}
START=${START:-0}   # the first game's index, to replay a stretch of the games
POOL=${POOL:-cf2ca6ba}   # the pool the game records name: a launch from a pairs file passes none of its own
AT=${AT:-}     # the callbacks the injections are aimed at, whatever their depth (empty: by depth)
LEAST=${LEAST:-1}   # the injections each kind of the model's asks needs at the least
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
[[ -f "$PAIRS" ]] || { log "no pairs file at $PAIRS"; exit 2; }
[[ ! -e "$OUT/refused" ]] || { log "REFUSED: $OUT/refused exists; move the directory away to rerun"; exit 2; }
if [[ -f "${JAR%.jar}.commit" ]]; then
  want=$(cat "${JAR%.jar}.commit"); head=$(git -C "$WT" rev-parse HEAD)
  [[ -z "$(git -C "$WT" status --porcelain)" ]] || { log "the worktree $WT is not clean"; exit 2; }
  if [[ "$want" != "$head" ]]; then
    git -C "$WT" diff --quiet "$want" "$head" -- forge-gui/res || { log "forge-gui/res differs between $want and the worktree's $head"; exit 2; }
    export ANVIL_ALLOW_JAR_MISMATCH=1
    log "the worktree is at $head and the jar is $want; forge-gui/res is the same tree at both"
  fi
else
  export ANVIL_ALLOW_JAR_MISMATCH=1
  log "DRY RUN: the jar $JAR names no commit, so this is no proof of a commit"
fi
export FORGE_DIR=$WT
log "chain start tag=$TAG jar=$JAR sha256=$(sha256sum "$JAR" | cut -c1-16) games=$GAMES start=$START workers=$WORKERS at='$AT' least=$LEAST"

arm() { # name, proof mode, the driver's arguments: plays the games
  local name=$1 mode=$2 args=$3 rc
  ANVIL_EXTRA_JVM_OPTS="-Danvil.v2.proof=$mode -Danvil.v2.proof.dir=$OUT/refused -Danvil.v2.proof.walk=$WALK -Danvil.v2.audit.clock=$CLOCK${AT:+ -Danvil.v2.proof.at=$AT}" \
    uv run python -m anvil.bridge.harness launch --pairs-file "$PAIRS" --games "$GAMES" --start-index "$START" \
      --workers "$WORKERS" \
      --bridge local-random --bridge-seats 0 --no-tape --purpose "cp-$TAG-$name" --seed-base "$SEED_BASE" \
      --pool-version "$POOL" \
      --jar "$JAR" --forge-args "$args" > "$OUT/$name.log" 2>&1
  rc=$?
  log "arm $name ended rc=$rc"
  return $rc
}
latest() { ls -dt "$REPO"/data/runs/cp-"$TAG"-"$1"-* 2>/dev/null | head -1; }

# the inject arm writes what the oracle arm reads, so it runs first
arm inject inject "-v2frame beside-results -v2seat random" || { log "RESULT: FAILED, the inject arm did not finish"; exit 3; }
arm oracle oracle "-v2frame beside-results -v2seat random" || { log "RESULT: FAILED, the oracle arm did not finish"; exit 3; }

uv run python scripts/b1_ctl_proof_report.py --inject "$(latest inject)" --oracle "$(latest oracle)" \
  --games "$GAMES" --statics "$OUT/refused" --aim "$AT" --least "$LEAST" --require > "$OUT/report.txt" 2>&1
rc=$?
tail -n 60 "$OUT/report.txt" | tee -a "$OUT/queue.log"
uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest inject)" > "$OUT/frames.txt" 2>&1
fc=$?
tail -n 6 "$OUT/frames.txt" | tee -a "$OUT/queue.log"
uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest oracle)" > "$OUT/frames-oracle.txt" 2>&1
fo=$?
tail -n 6 "$OUT/frames-oracle.txt" | tee -a "$OUT/queue.log"
[[ $fo -eq 0 ]] || fc=$fo
if [[ $rc -eq 0 && $fc -eq 0 ]]; then
  log "RESULT: PASSED"
else
  log "RESULT: FAILED, the bar is missed (report rc=$rc, frame check rc=$fc)"; exit 3
fi
