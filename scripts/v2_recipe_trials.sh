#!/usr/bin/env bash
# Short fits that try three changes to the first rung's recipe (`O-233`; docs/design/v2-first-rung.md, section 3a, holds
# the rules). Each is read on the first 1,024 held-out games, as are the two states of `v2-rung-11520-r2` they stand beside.
# Three start from an empty network and take 4,000 steps, beside that fit's first state:
#   seed1  the recipe unchanged from other starting weights: how far two fits of one recipe differ
#   any    sets learned in any order
#   apart  the value head clipped apart
# Two go on from its state at 80,000 steps to 96,000, beside its last state:
#   cool   the rate falls in a line to zero
#   all    the three changes together
# The same command resumes it: a state or a read that is written is not made again. A STOP file in the folder ends it
# at the next state, or at once while the fit is off the card. Exit codes: 0 whole, 1 a failure, 3 stopped.
#   uv run python -m anvil.runs launch --name v2-recipe-trials --dir data/training/v2-recipe-trials --launched-by '<name> [<ref>]' \
#     --stall-min 45 --resume-on-gone -- bash <worktree>/scripts/v2_recipe_trials.sh
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}
CODE=$(cd "$(dirname "$0")/.." && pwd); cd "$CODE" || exit 1
DIR=$REPO/data/training/v2-recipe-trials; BASE=$REPO/data/training/v2-rung-11520-r2/run; PY=$REPO/.venv/bin/python
STORE=$REPO/data/runs/v2-labels-train-20261225-120546; HELD=$REPO/data/runs/v2-labels-held-20261225-100853
export PYTHONPATH=$CODE
mkdir -p "$DIR/reads"
"$PY" -c "import anvil, sys; sys.exit(not anvil.__file__.startswith('$CODE/'))" || { echo "[trials] the code is not $CODE's"; exit 1; }
echo "[trials] code $(git rev-parse --short HEAD) in $CODE"

look() {        # look NAME STATE: the state's read and its health, once each
  [[ -s "$DIR/reads/$1.json" ]] && return 0
  "$PY" scripts/v2_health.py "$2" --panel "$REPO/data/runs/v2-health/panel.pkl" > "$DIR/reads/$1.health.txt" 2>&1; echo "[trials] $1: health rc $?"
  "$PY" scripts/v2_fit_read.py --state "$2" --store "$HELD" --games 1024 --workers 16 --out "$DIR/reads/$1.json" > "$DIR/reads/$1.txt" 2>&1
  [[ -s "$DIR/reads/$1.json" ]] || { echo "[trials] $1: the read failed"; tail -3 "$DIR/reads/$1.txt"; return 1; }
  echo "[trials] $1: read"
}
fit() {         # fit NAME LAST FROM FLAGS...: states up to iter-LAST, from the state FROM or from nothing (-)
  local name=$1 last=$2 from=$3 run=$DIR/$1 start=() tries=0 rc; shift 3
  while [[ ! -e "$run/iter-$last/manifest.json" ]]; do
    [[ -e "$DIR/STOP" ]] && { echo "[trials] stopped before a state of $name"; exit 3; }
    start=(); [[ $from != - ]] && ! ls "$run"/iter-*/manifest.json > /dev/null 2>&1 && start=(--clone-of "$from")
    before=$(ls "$run"/iter-*/manifest.json 2>/dev/null | wc -l)
    "$PY" scripts/v2_train.py --store "$STORE" --games 11520 --run "$run" "${start[@]}" --iterations 1 --steps 4000 --batch 256 \
      --lr 1e-4 --warmup 1000 --shares priority=0.15,pay=0.3 --workers 8 --yield-gpu --stop-file "$DIR/STOP" "$@"
    rc=$?
    (( $(ls "$run"/iter-*/manifest.json 2>/dev/null | wc -l) > before )) && { tries=0; continue; }
    (( rc == 3 )) && exit 3
    (( ++tries < 3 )) || { echo "[trials] $name wrote no state, rc $rc, three times"; exit 1; }
    sleep 60
  done
  look "$name" "$run/iter-$last" || exit 1
}
ANY="--any-order true"; APART="--clip-apart true"; COOL="--cool-from 80000 --cool-to 96000"
fit any 0001 - $ANY
look base-0001 "$BASE/iter-0001" || exit 1
fit seed1 0001 - --init-seed 1
fit apart 0001 - $APART
fit cool 0024 "$BASE/iter-0020" $COOL
look base-0024 "$BASE/iter-0024" || exit 1
fit all 0024 "$BASE/iter-0020" $ANY $APART $COOL
echo "[trials] whole"
