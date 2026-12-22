#!/usr/bin/env bash
# Build 1 of M14, the wire client (registry O-096): the proof that v2's seat is answered over the wire as the
# rulings of 12-19 say (docs/design/m14-running-record.md, 12-19 07:25; docs/design/v2-controller.md).
#
#   bash scripts/b1_wire_proof.sh <tag> [games]          games defaults to 240
#
# The jar is data/runs/m14-b1/forge-b1-<tag>.jar (scripts/b1_build.sh); JAR=<path> names another. In every arm
# seat 0 is v2's controller and seat 1 the heuristic, on the pairs and the seeds of the controller's proof, in
# the pool POOL, with the draw clock far out. The arms, each a run under data/runs/wp-<tag>-<arm>-*:
#
#   random    -v2seat random, with no wire. Its frames are what the replay arm is answered from and what the
#             served network is fitted on. The frame checker finds no problem in them and its self-test
#             holds, and they hold payment, cost-part and target asks that the seat answered, with no
#             callback left to the heuristic on v2's seat but those STOCK_ALLOWED names (the tripwire).
#   replay    -v2seat wire, against a server that answers each ask with the answer the random arm's frame
#             holds for it (scripts/v2_serve.py --replay). The server counts every ask whose records are not
#             that frame's own bytes, and the arm's frames are the random arm's: a game answered over the wire
#             is the game its answers make, and the server was sent the frame byte for byte.
#   served-a  -v2seat wire, against a network served alone and sampled. The network is a short fit the chain
#   served-b  makes on the random arm's own frames, from the rows its seat answered (the outcome source, which
#             learns from the model's rows and the log-probabilities the random answerer wrote), so its fit
#             record serves the tasks of the asks those frames hold: the payment, the cost parts, the targets
#             and the rest. A recorded heuristic seat's frames hold none of them. The two arms play the same
#             games; the server's dump of each game is the game's frame; each game's fault counters are the
#             same on both sides; and served-a's frames pass the frame checker and its self-test and hold
#             the same asks answered by the network.
#   faults    The same server with faults and losses put in answers' places by a schedule: the six reasons a
#             server gives, four replies no ask takes, five ways to lose a session, a stream dropped as a game
#             is opened, and a game the server does not hold. The rates are set apart for a priority ask, for
#             another ask outside an action and for an ask inside one, so that each place holds some. A game
#             is void exactly where the schedule lost it, as wire_void, of the kind that loss reads as and at
#             the ask the schedule names; every other game's fault counters are the same on both sides, and
#             every fault has a row stamped `fault`; a game the server did not hold is played whole on the
#             fault `record`; and the server's copy of each game is its frame, or the start of it where the
#             game is void.
#   inner     The same server with faults and losses at the asks inside actions alone, and the listing's two
#             tests off (-Danvil.v2.skip=pay), so that the engine refuses many of the actions the asks are in:
#             a fault inside an action the undo then takes back, and a loss inside an action.
#   restart   The same server with no schedule, stopped under its workers twice and started again. Every game
#             is whole or void as wire_void, no worker's invocation has more void games than there were
#             stops, and every game that is not void is the game served-a played, in every byte but the end
#             record's wall time, with nothing taken out.
#   In the faults, inner and restart arms the frame checker finds no problem: every ask has an answer, a
#   fault's among them, but the one ask a void game was lost in (b1_wire_report.py open).
#
# The flags-off arm of the bar is scripts/b1_prove.sh's, on the same jar. The chain exits 3 when a line of the
# bar is missed. An arm that is on disk whole is read again and not played again. Launch:
#   uv run python -m anvil.runs launch --name b1-wire-proof-<tag> --dir data/runs/m14-b1/wire-proof-<tag> \
#     --watch 'data/runs/wp-<tag>-*' --launched-by '<name> [<ref>]' --stall-min 60 \
#     -- bash scripts/b1_wire_proof.sh <tag>
set -u
TAG=${1:?usage: b1_wire_proof.sh <tag> [games]}; GAMES=${2:-240}
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO"
WT=${WT:-$REPO/../forge-b1c}; B1=$REPO/data/runs/m14-b1
OUT=${OUT:-$B1/wire-proof-$TAG}; mkdir -p "$OUT"
JAR=${JAR:-$B1/forge-b1-$TAG.jar}
PAIRS=${PAIRS:-$REPO/data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt}
POOL=${POOL:-cf2ca6ba}
# the fit: the games of the random arm it reads, and its steps, each a batch of whole seat-games
FIT_GAMES=${FIT_GAMES:-120}; FIT_STEPS=${FIT_STEPS:-40}; FIT_BATCH=${FIT_BATCH:-4}
# A seat-game is cut into chunks of this many positions for memory, and the gradients are summed, so the
# step is the same step. At 64 a long game of version 5 (a payment is several asks) filled the 24 GB card.
FIT_CHUNK=${FIT_CHUNK:-16}
# what the frames of the random arm and of served-a must hold answered by v2's seat, and the callbacks the
# heuristic may still answer there (the bar's tripwire names every other)
FIT_SERVES=${FIT_SERVES:-priority,pay,cost,target}   # the tasks the fit record must serve
NEED_ASKS=${NEED_ASKS:-payManaCost:source,getCostDecisionMaker:,chooseTargetsFor:target}
STOCK_ALLOWED=${STOCK_ALLOWED:-chooseCardName,chooseCardsPile}
WORKERS=${WORKERS:-12}; SEED_BASE=${SEED_BASE:-20261216}; CLOCK=${CLOCK:-36000}; PORT=${PORT:-50171}
FAULT_RATE=${FAULT_RATE:-0.03}; VOID_RATE=${VOID_RATE:-0.002}; STOPS=${STOPS:-40 60}
OTHER_FAULT_RATE=${OTHER_FAULT_RATE:-0.15}; INNER_FAULT_RATE=${INNER_FAULT_RATE:-0.3}
INNER_VOID_RATE=${INNER_VOID_RATE:-0.03}; OPEN_RATE=${OPEN_RATE:-0.02}
ARMS=${ARMS:-random replay served-a served-b faults inner restart}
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
  log "DRY RUN: the jar $JAR names no commit, so this is no proof of a commit"
fi
export FORGE_DIR=$WT
log "chain start tag=$TAG jar=$JAR sha256=$(sha256sum "$JAR" | cut -c1-16) games=$GAMES workers=$WORKERS port=$PORT arms='$ARMS'"

latest() { ls -dt "$REPO"/data/runs/wp-"$TAG"-"$1"-2* 2>/dev/null | head -1; }
PIDFILE=$OUT/server.pid
serve() { # name, the counters' file, then the server's arguments: starts a server and waits until it serves
  local name=$1 counters=$2 pid; shift 2
  : > "$OUT/$name.ready"
  uv run python scripts/v2_serve.py --port "$PORT" --counters "$counters" "$@" 2>&1 \
    | tee -a "$OUT/$name.server.log" >> "$OUT/$name.ready" &
  for _ in $(seq 1 120); do
    if grep -q "^v2 server on" "$OUT/$name.ready"; then
      pid=$(ss -ltnpH "sport = :$PORT" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -1)
      echo "$pid" > "$PIDFILE"
      [[ -n "$pid" ]] && return 0
    fi
    sleep 1
  done
  log "the server of $name did not serve in two minutes"; tail -n 5 "$OUT/$name.server.log" | tee -a "$OUT/queue.log"
  return 1
}
unserve() { # stops the server the pid file names, and waits until its port is free
  local pid; pid=$(cat "$PIDFILE" 2>/dev/null)
  [[ -n "$pid" ]] || return 0
  kill -TERM "$pid" 2>/dev/null
  for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  : > "$PIDFILE"
}
trap 'unserve' EXIT
play() { # name, the driver's arguments, more JVM options: plays the games
  local name=$1 args=$2 opts=${3:-} rc had
  if [[ -n "$(latest "$name")" ]]; then
    had=$(cat "$(latest "$name")"/workers/*/v2.idx.jsonl 2>/dev/null | wc -l)
    [[ "$had" == "$GAMES" ]] || { log "arm $name is on disk at $(latest "$name") with $had games, not $GAMES: move it away"; return 2; }
    log "arm $name is on disk at $(latest "$name")"; return 0
  fi
  ANVIL_EXTRA_JVM_OPTS="$opts -Danvil.v2.audit.clock=$CLOCK" \
    uv run python -m anvil.bridge.harness launch --pairs-file "$PAIRS" --games "$GAMES" \
      --workers "$WORKERS" --bridge local-random --bridge-seats 0 --no-tape --purpose "wp-$TAG-$name" \
      --pool-version "$POOL" --seed-base "$SEED_BASE" --jar "$JAR" --forge-args "$args" > "$OUT/$name.log" 2>&1
  rc=$?
  log "arm $name ended rc=$rc"
  return $rc
}
MISSED=0
read_() { # what, then the command: runs a read of the bar, logs its lines and counts a miss
  local what=$1 rc; shift
  "$@" > "$OUT/$what.txt" 2>&1; rc=$?
  tail -n 14 "$OUT/$what.txt" | sed "s/^/[$what] /" | tee -a "$OUT/queue.log"
  [[ $rc -eq 0 ]] || { MISSED=$((MISSED + 1)); log "MISSED: $what (rc=$rc)"; }
}
report() { uv run python scripts/b1_wire_report.py "$@"; }
wire="-v2frame beside-results -v2seat wire:127.0.0.1:$PORT"
has() { [[ " $ARMS " == *" $1 "* ]]; }

if has random; then
  play random "-v2frame beside-results -v2seat random" || { log "RESULT: FAILED, the random arm did not finish"; exit 3; }
  read_ random-check uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest random)" --self-test
  read_ random-asks report asks "$(latest random)" --need "$NEED_ASKS" --stock-allowed "$STOCK_ALLOWED" --no-faults --require
fi

if has replay; then
  [[ -n "$(latest random)" ]] || { log "the replay arm needs the random arm"; exit 2; }
  if [[ -z "$(latest replay)" ]]; then serve replay "$OUT/replay.counters.json" --replay "$(latest random)" || exit 3; fi
  play replay "$wire -v2ckpt replay" || { log "RESULT: FAILED, the replay arm did not finish"; exit 3; }
  unserve
  read_ replay-frames report frames "$(latest random)" "$(latest replay)" --require
  read_ replay-server report replayed "$OUT/replay.counters.json" --games "$GAMES" --require
fi

FIT=$OUT/fit
if has served-a || has served-b || has faults || has inner || has restart; then
  if [[ ! -d "$FIT/iter-0001" ]]; then
    [[ -n "$(latest random)" ]] || { log "the fit needs the random arm: its frames are the store"; exit 2; }
    uv run python scripts/v2_train.py --store "$(latest random)" --games "$FIT_GAMES" --run "$FIT" --iterations 1 \
        --source outcome --batch "$FIT_BATCH" --steps "$FIT_STEPS" --warmup 5 --chunk "$FIT_CHUNK" > "$OUT/fit.log" 2>&1 \
      || { log "RESULT: FAILED, the fit did not finish"; tail -n 5 "$OUT/fit.log" | tee -a "$OUT/queue.log"; exit 3; }
  fi
  tail -n 1 "$OUT/fit.log" | tee -a "$OUT/queue.log"
  read_ fit-serves report fit "$FIT/iter-0001" --serves "$FIT_SERVES" --require
  log "the network served is $FIT/iter-0001 sha256=$(sha256sum "$FIT/iter-0001/model.pt" | cut -c1-16)"
fi
model=(--state "$FIT/iter-0001" --alone --sample --salt 1)

for arm in served-a served-b; do
  has $arm || continue
  if [[ -z "$(latest $arm)" ]]; then serve $arm "$OUT/$arm.counters.json" "${model[@]}" --dump "$OUT/$arm.dump" || exit 3; fi
  play $arm "$wire -v2ckpt fit-iter-0001" || { log "RESULT: FAILED, the $arm arm did not finish"; exit 3; }
  unserve
  read_ $arm-received report received "$(latest $arm)" "$OUT/$arm.dump" --require
  read_ $arm-faults report faults "$(latest $arm)" "$OUT/$arm.counters.json" --games "$GAMES" --require
  if [[ $arm == served-a ]]; then
    read_ $arm-check uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest $arm)" --self-test
    read_ $arm-closures report closures "$(latest $arm)" --require
    read_ $arm-asks report asks "$(latest $arm)" --need "$NEED_ASKS" --stock-allowed "$STOCK_ALLOWED" --require
  else
    read_ $arm-check uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest $arm)"
  fi
done
if has served-a && has served-b; then
  read_ served-frames report frames "$(latest served-a)" "$(latest served-b)" --require
fi

if has faults; then
  if [[ -z "$(latest faults)" ]]; then
    serve faults "$OUT/faults.counters.json" "${model[@]}" --fault-rate "$FAULT_RATE" --void-rate "$VOID_RATE" \
      --other-fault-rate "$OTHER_FAULT_RATE" --inner-fault-rate "$INNER_FAULT_RATE" \
      --inner-void-rate "$INNER_VOID_RATE" --open-drop-rate "$OPEN_RATE" --open-refuse-rate "$OPEN_RATE" \
      --inject-seed 1 --deadline-ms 4000 --dump "$OUT/faults.dump" || exit 3
  fi
  play faults "$wire -v2ckpt fit-iter-0001" || { log "RESULT: FAILED, the faults arm did not finish"; exit 3; }
  unserve
  read_ faults-faults report faults "$(latest faults)" "$OUT/faults.counters.json" --games "$GAMES" --require \
    --need server_decline,model_error,unfit,trivial_ask,record,memory,invalid_reply,void:hang,void:late,void:drop,void:desync,void:cursor,void:open,unheld,inner,form:one,form:set,form:yes_no,form:order
  read_ faults-received report received "$(latest faults)" "$OUT/faults.dump" --counters "$OUT/faults.counters.json" --require
  read_ faults-check uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest faults)"
  read_ faults-open report open "$(latest faults)" --checker "$OUT/faults-check.txt" --require
  read_ faults-asks report asks "$(latest faults)" --stock-allowed "$STOCK_ALLOWED"
fi

if has inner; then
  if [[ -z "$(latest inner)" ]]; then
    serve inner "$OUT/inner.counters.json" "${model[@]}" --fault-rate 0 --void-rate 0 --other-fault-rate 0 \
      --inner-fault-rate 0.5 --inner-void-rate 0.05 --inject-seed 2 --deadline-ms 4000 || exit 3
  fi
  play inner "$wire -v2ckpt fit-iter-0001" "-Danvil.v2.skip=pay" || { log "RESULT: FAILED, the inner arm did not finish"; exit 3; }
  unserve
  read_ inner-faults report faults "$(latest inner)" "$OUT/inner.counters.json" --games "$GAMES" --require \
    --need inner,inner-undone,void-inner
  read_ inner-check uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest inner)"
  read_ inner-open report open "$(latest inner)" --checker "$OUT/inner-check.txt" --require
fi

if has restart; then
  STOPPER=
  if [[ -z "$(latest restart)" ]]; then
    serve restart "$OUT/restart.counters.0.json" "${model[@]}" --dump "$OUT/restart.dump" || exit 3
    ( # the server is stopped under its workers, and started again a little later, at each of STOPS
      n=0
      for at in $STOPS; do
        sleep "$at"; n=$((n + 1))
        unserve; log "stopped the server under its workers (stop $n)"
        sleep 8
        serve restart "$OUT/restart.counters.$n.json" "${model[@]}" --dump "$OUT/restart.dump" && log "started the server again"
      done
    ) &
    STOPPER=$!
  fi
  play restart "$wire -v2ckpt fit-iter-0001" || { log "RESULT: FAILED, the restart arm did not finish"; exit 3; }
  [[ -z "$STOPPER" ]] || wait "$STOPPER" 2>/dev/null
  unserve
  NSTOPS=$(echo $STOPS | wc -w)
  read_ restart-voids report voids "$(latest restart)" --games "$GAMES" --most $((WORKERS * NSTOPS)) --stops "$NSTOPS" --require
  read_ restart-received report received "$(latest restart)" "$OUT/restart.dump" --closes-lost $((WORKERS * NSTOPS)) --require
  if [[ -n "$(latest served-a)" ]]; then
    read_ restart-frames report frames "$(latest served-a)" "$(latest restart)" --skip-void --wall-time-only --require
  else
    MISSED=$((MISSED + 1)); log "MISSED: restart-frames, there is no served-a arm to hold the restart arm's games to"
  fi
  read_ restart-check uv run python scripts/v2_frame_check.py --jobs "${CHECK_JOBS:-6}" "$(latest restart)"
  read_ restart-open report open "$(latest restart)" --checker "$OUT/restart-check.txt" --require
fi

if [[ $MISSED -eq 0 ]]; then
  log "RESULT: PASSED"
else
  log "RESULT: FAILED, $MISSED reads of the bar are missed"; exit 3
fi
