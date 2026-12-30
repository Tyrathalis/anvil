#!/usr/bin/env bash
# One budget's fit of the first rung (docs/design/v2-first-rung.md, section 3): the first GAMES training games, 96,000
# steps at batch 256, a state every 4,000, the learning rate falling to zero over the last 16,000. The same command starts it and resumes it at the last state. Each state is
# a process of its own, so a STOP file in the run's folder is obeyed within one, about 20 minutes. While another
# program holds the GPU the fit takes itself off the card and waits (`anvil/v2/parking.py`); a STOP file ends it then at
# once. A process that dies, as one may whose memory another program has just taken, is tried again from the last state,
# three times in a row at most.
# It runs the code of the checkout this file is in, by the repository's own environment: launch it from a worktree and
# the main folder may be edited while it runs. The worktree needs a link to `data/embeddings`.
# Exit codes: 0 all states are written, 1 a failure, 3 stopped by a STOP file.
#   uv run python -m anvil.runs launch --name v2-rung-11520 --dir data/training/v2-rung-11520 --launched-by '<name> [<ref>]' \
#     --stall-min 45 --resume-on-gone -- env GAMES=11520 bash <worktree>/scripts/v2_rung_fit.sh
#   env: GAMES; POOL (scripts/v2_pool.sh) and STORE, the training games of that pool; NAME, STEPS, STATES, WORKERS (a smoke's)
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}
CODE=$(cd "$(dirname "$0")/.." && pwd); cd "$CODE" || exit 1
: "${GAMES:?the budget}"
NAME=${NAME:-v2-rung-$GAMES}; STEPS=${STEPS:-4000}; STATES=${STATES:-24}; WORKERS=${WORKERS:-8}
DIR=$REPO/data/training/$NAME; RUN=$DIR/run
. scripts/v2_pool.sh
[[ $POOL != dc ]] || STORE=${STORE:-$REPO/data/runs/v2-labels-train-20261225-120546}
: "${STORE:?the training games of the pool $POOL}"
export PYTHONPATH=$CODE
mkdir -p "$RUN"
written() { ls "$RUN"/iter-*/manifest.json 2>/dev/null | wc -l; }
"$REPO/.venv/bin/python" -c "import anvil, sys; sys.exit(not anvil.__file__.startswith('$CODE/'))" \
  || { echo "[fit] the code is not $CODE's"; exit 1; }
echo "[fit] $NAME: $GAMES games, code $(git rev-parse --short HEAD) in $CODE, $(written) of $STATES states written"
tries=0
while (( $(written) < STATES )); do
  [[ -e "$DIR/STOP" ]] && { echo "[fit] stopped at $(written) states"; exit 3; }
  before=$(written)
  "$REPO/.venv/bin/python" scripts/v2_train.py --store "$STORE" --cards "$CARDS" --abilities "$ABILITIES" --games "$GAMES" --run "$RUN" --iterations 1 \
    --steps "$STEPS" --batch 256 --lr 1e-4 --warmup 1000 --shares priority=0.15,pay=0.3 \
    --any-order true --clip-apart true --cool-from 80000 --cool-to 96000 --workers "$WORKERS" --yield-gpu --stop-file "$DIR/STOP"
  rc=$?
  # the trainer also exits 1 where a game did not read, with its state written and the game named
  (( $(written) > before )) && { tries=0; continue; }
  (( rc == 3 )) && { echo "[fit] stopped while parked, at $before states"; exit 3; }
  (( ++tries < 3 )) || { echo "[fit] no state was written, rc $rc, three times"; exit 1; }
  echo "[fit] no state was written, rc $rc: try $((tries + 1)) in a minute"; sleep 60
done
echo "[fit] whole: $(written) states"
