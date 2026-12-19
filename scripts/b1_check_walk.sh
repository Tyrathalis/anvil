#!/usr/bin/env bash
# Build 1 of M14, the payability check (registry O-072): the whole-state walk around each listing, with the
# listing's two tests on and off. It shows that the tests leave the game as they found it, beside the `rec` and
# `rec-off` arms of scripts/b1_check_read.sh, which show it by the games played.
#
#   bash scripts/b1_check_walk.sh <tag> [games]          games defaults to 12
#
# The jar is data/runs/m14-b1/forge-b1-<tag>.jar (scripts/b1_build.sh). Two arms play the same recorded heuristic
# games with -Danvil.v2.audit=on, which walks the whole state before and after each listing and prints the fields
# that differ; the second arm adds -Danvil.v2.skip=pay,tgt. The listing changes caches with the tests off too, so
# the read is of names: no field name in the tests-on arm only (`b1_check_read.py walk`, which exits 3 otherwise).
# It is not launched as a run; twelve games take about half an hour on six workers.
set -u

TAG=${1:?usage: b1_check_walk.sh <tag> [games]}
GAMES=${2:-12}
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO" || exit 2
export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}
export FORGE_DIR=${FORGE_DIR:-$REPO/../forge-b1c}
PAIRS=${PAIRS:-data/runs/promo-e4-avg5arm-s0-20261216-012818/pairs.txt}

dirs=()
for arm in on off; do
  extra="-Danvil.v2.audit=on -Danvil.v2.audit.clock=36000"
  [[ $arm == off ]] && extra="$extra -Danvil.v2.skip=pay,tgt"
  ANVIL_EXTRA_JVM_OPTS="$extra" uv run python -m anvil.bridge.harness launch \
    --pairs-file "$PAIRS" --games "$GAMES" --workers 6 \
    --bridge local-random --bridge-seats 2 --no-tape --purpose "walk-$TAG-$arm" --seed-base 20261216 \
    --jar "data/runs/m14-b1/forge-b1-$TAG.jar" --forge-args "-v2frame beside-results" || exit 3
  dirs+=("$(ls -d data/runs/walk-"$TAG"-"$arm"-* | tail -1)")
done
uv run python scripts/b1_check_read.py walk "${dirs[0]}" "${dirs[1]}"
