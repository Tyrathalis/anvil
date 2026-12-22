#!/usr/bin/env bash
# Build 1 of M14, the payability check (registry O-072; contracts 2.4.3, 2.4.4 and 2.4.6): the corpus read of the
# option listing's two tests, the mana bound and the target test (the fork's V2Check).
#
#   bash scripts/b1_check_read.sh <tag> [games]          games defaults to 240
#
# The jar is data/runs/m14-b1/forge-b1-<tag>.jar (scripts/b1_build.sh); JAR=<path> names another, for a dry run of
# a jar no commit names. Five arms play the same pairs and seeds:
#
#   audit     Seat 0 is v2's controller with the seeded random answerer, seat 1 the heuristic. At every AUDIT-th
#             priority ask of the seat, each option the engine's play test passes, those the tests closed among
#             them, is played under a mark through the engine's own procedure with the heuristic answering, read,
#             and undone (contracts 2.4.6: the auto-payer as a cross-check, in the mainline under a mark).
#   play      The same seats with no audit: what the tests leave of refused actions in play.
#   play-off  The same with both tests off (-Danvil.v2.skip=pay,tgt): the listing as it stood at 6144947532.
#   rec       Two heuristic seats with the frame writer on. A pick of the heuristic that a test had closed is
#             counted, with whether the play stood.
#   rec-off   The same with both tests off. `rec` and `rec-off` play the same games exactly when the tests leave
#             the game as they found it, which is the listing's rule (v2-controller.md).
#
# The bar, written before the first run (m14-running-record.md, 12-18): in `audit` and in `rec`, no option a test
# closed stands; no game voids; `rec` and `rec-off` are the same games in their event records and result rows; and
# the frame checker finds no problem in the frames of `play` and `rec`. Exactness has no bar. The chain exits 3
# when the bar is missed.
#
# No game is cut by a clock: the draw clock is set far out, so that the box's load decides nothing.
# GPP=<n> sets the games a pair plays (the harness's default is 5), so that GPP=1 spreads a read over as many
# pairs as it has games. AUDIT_OPTS adds JVM options to the audit arm, such as -Danvil.v2.check.audit.max=<n>,
# the most options tried at one ask (32 when unset; an ask with more is counted `audit_capped` and not tried whole).
# Launch:
#   uv run python -m anvil.runs launch --name b1-check-<tag> --dir data/runs/m14-b1/check-<tag> \
#     --watch 'data/runs/ck-<tag>-*' --launched-by '<name> [<ref>]' --stall-min 60 \
#     -- bash scripts/b1_check_read.sh <tag>
set -u
TAG=${1:?usage: b1_check_read.sh <tag> [games]}; GAMES=${2:-240}
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
WT=${WT:-$REPO/../forge-b1}; B1=$REPO/data/runs/m14-b1
OUT=${OUT:-$B1/check-$TAG}; mkdir -p "$OUT"
JAR=${JAR:-$B1/forge-b1-$TAG.jar}
PAIRS=${PAIRS:-$REPO/data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt}
WORKERS=${WORKERS:-12}; SEED_BASE=${SEED_BASE:-20261216}; CLOCK=${CLOCK:-36000}; AUDIT=${AUDIT:-4}
ARMS=${ARMS:-audit play play-off rec rec-off rec-nowriter}
POOL=${POOL:-cf2ca6ba}   # the pool the game records name: a launch from a pairs file passes none of its own
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
[[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
[[ -f "$PAIRS" ]] || { log "no pairs file at $PAIRS"; exit 2; }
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
  log "DRY RUN: the jar $JAR names no commit, so this is no read of a commit"
fi
export FORGE_DIR=$WT
log "chain start tag=$TAG jar=$JAR sha256=$(sha256sum "$JAR" | cut -c1-16) games=$GAMES workers=$WORKERS audit=$AUDIT arms='$ARMS'"

arm() { # name, bridged seats, JVM options, the driver's arguments
  local name=$1 seats=$2 opts=$3 args=$4 rc
  if [[ -n "$(latest "$name")" && -f "$(latest "$name")/summary.json" ]]; then
    # an arm on disk is this read's own only if it played this read's games (a dry run of fewer was reused, 12-18)
    local had; had=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['games'])" "$(latest "$name")/run.json" 2>/dev/null)
    if [[ "$had" != "$GAMES" ]]; then
      log "arm $name is on disk at $(latest "$name") with ${had:-no} games, not $GAMES: move it away"; return 2
    fi
    log "arm $name is on disk at $(latest "$name")"; return 0
  fi
  ANVIL_EXTRA_JVM_OPTS="$opts -Danvil.v2.audit.clock=$CLOCK" \
    uv run python -m anvil.bridge.harness launch --pairs-file "$PAIRS" --games "$GAMES" \
      --workers "$WORKERS" --bridge local-random --bridge-seats "$seats" --no-tape --purpose "ck-$TAG-$name" \
      --pool-version "$POOL" \
      ${GPP:+--games-per-pair "$GPP"} \
      --seed-base "$SEED_BASE" --jar "$JAR" ${args:+--forge-args "$args"} > "$OUT/$name.log" 2>&1
  rc=$?
  log "arm $name ended rc=$rc"
  return $rc
}
latest() { ls -dt "$REPO"/data/runs/ck-"$TAG"-"$1"-2* 2>/dev/null | head -1; }

for a in $ARMS; do
  case $a in
    audit)    arm audit 0 "-Danvil.v2.check.audit=$AUDIT -Danvil.v2.check.audit.print=${AUDIT_PRINT:-60} ${AUDIT_OPTS:-}" "-v2frame beside-results -v2seat random" ;;
    play)     arm play 0 "" "-v2frame beside-results -v2seat random" ;;
    play-off) arm play-off 0 "-Danvil.v2.skip=pay,tgt" "-v2frame beside-results -v2seat random" ;;
    rec)      arm rec 2 "" "-v2frame beside-results" ;;
    rec-off)  arm rec-off 2 "-Danvil.v2.skip=pay,tgt" "-v2frame beside-results" ;;
    # the same heuristic games with no frame written, so none of v2's code runs: the writer against no writer. The
    # stock tripwire is at its default here as in every arm (interface version 6, point 7; O-188): v2's seat and a
    # recorded seat cap a loop as the stock controller does, so a game the tripwire caps is capped in both arms
    rec-nowriter) arm rec-nowriter 2 "" "" ;;
    *) log "no arm named $a"; exit 2 ;;
  esac || { log "RESULT: FAILED, the arm $a did not finish"; exit 3; }
done

bad=0
for a in $ARMS; do
  [[ $a == rec-nowriter ]] && continue    # it writes no frame: its read is the rows, below
  more=(--games "$GAMES"); [[ $a == audit ]] && more+=(--judged)   # a short run and an unjudged audit miss the bar (O-201)
  { echo "== $a: $(latest "$a")"; uv run python scripts/b1_check_read.py sum "$(latest "$a")" --require "${more[@]}"; } > "$OUT/sum-$a.txt" 2>&1 \
    || { log "the arm $a misses the bar (see $OUT/sum-$a.txt)"; bad=1; }
  tail -n 1 "$OUT/sum-$a.txt" | tee -a "$OUT/queue.log"
  grep -h "\[v2-check\]" "$(latest "$a")"/workers/*/out.log > "$OUT/faults-$a.txt" 2>/dev/null
done
if [[ " $ARMS " == *" rec "* && " $ARMS " == *" rec-off "* ]]; then
  uv run python scripts/b1_check_read.py same "$(latest rec)" "$(latest rec-off)" > "$OUT/same.txt" 2>&1 || bad=1
  tail -n 2 "$OUT/same.txt" | tee -a "$OUT/queue.log"
fi
if [[ " $ARMS " == *" rec "* && " $ARMS " == *" rec-nowriter "* ]]; then
  uv run python scripts/b1_check_read.py rows "$(latest rec)" "$(latest rec-nowriter)" --games "$GAMES" > "$OUT/rows.txt" 2>&1 \
    || { log "the recorded games are not the games with no writer (see $OUT/rows.txt)"; bad=1; }
  tail -n 2 "$OUT/rows.txt" | tee -a "$OUT/queue.log"
fi
for a in play rec; do
  [[ " $ARMS " == *" $a "* ]] || continue
  uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest "$a")" > "$OUT/frames-$a.txt" 2>&1 || { log "the frame checker finds a problem in $a"; bad=1; }
  tail -n 3 "$OUT/frames-$a.txt" | tee -a "$OUT/queue.log"
done
if [[ $bad -eq 0 ]]; then
  log "RESULT: PASSED"
else
  log "RESULT: FAILED, the bar is missed"; exit 3
fi
