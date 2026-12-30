#!/usr/bin/env bash
# The value's own branch, fitted on a rung's frozen trunk and put into its network (docs/design/v2-recipe.md, stage 4;
# docs/design/v2-first-rung.md, section 3d). It stores the encoded choices of the training games and of two sets of
# held-out games side by side, fits the branch, and writes the network the main run starts from to
# data/training/<NAME>/net. A part that is on disk is passed over. The branch must pass its rule against the head
# `both` that the same fit learns, or nothing is written and the exit code is 1.
#   uv run python -m anvil.runs launch --name <NAME> --dir data/training/<NAME> --launched-by '<name> [<ref>]' \
#     --stall-min 30 -- env NAME=<NAME> STATE=<rung>/run/iter-0024 TRAIN=<label games> HELD=<held-out games> \
#     bash scripts/v2_value_branch.sh
#   env: NAME, STATE, TRAIN, HELD (needed); CHOOSE, READ (held-out games each), FIT (the fit's arguments, a smoke's)
set -u
REPO=$(cd "$(dirname "$0")/.." && pwd); cd "$REPO" || exit 1
NAME=${NAME:?}; STATE=${STATE:?}; TRAIN=${TRAIN:?}; HELD=${HELD:?}; CHOOSE=${CHOOSE:-1024}; READ=${READ:-1536}
O=data/training/$NAME; mkdir -p "$O"
X="uv run python scripts/v2_value_branch.py"
[[ ! -e $O/net ]] || { echo "[value] $O/net is there"; exit 0; }

$X store --state "$STATE" --store "$TRAIN" --workers 20 --out "$O/train" & a=$!
{ $X store --state "$STATE" --store "$HELD" --games "$CHOOSE" --workers 6 --out "$O/choose" &&
  $X store --state "$STATE" --store "$HELD" --skip "$CHOOSE" --games $((CHOOSE + READ)) --pairs 0 --workers 6 --out "$O/read"; } & b=$!
bad=0; wait $a || bad=1; wait $b || bad=1
[[ $bad == 0 ]] || { echo "[value] the choices are not stored"; exit 1; }
if [[ ! -e $O/heads/read.json ]]; then
  $X fit --state "$STATE" --train "$O/train" --choose "$O/choose" --read "$O/read" --out "$O/heads" ${FIT:-} || exit 1
fi
uv run python - "$O/heads/read.json" <<'P' || { echo "[value] the branch with the pull does not pass its rule"; exit 1; }
import json, sys
r = json.load(open(sys.argv[1]))["read"]["branch+pull"]
print(f"[value] branch+pull: {r['less_both']:+.4f} ± {1.96 * r['se']:.4f} against `both`, passes {r['passes']}")
sys.exit(not r["passes"])
P
$X graft --state "$STATE" --branch "$O/heads/branch+pull.pt" --out "$O/net"
