#!/usr/bin/env bash
# The whole test suite in shards that run side by side, each file in exactly one. Exits 1 if any shard fails, and
# prints the output of each that did. Threads are capped, since every shard would otherwise take all the cores.
# The tests of SPLIT, a file that mostly waits, are dealt over the shards one by one.
#   bash scripts/pytest_shards.sh [pytest arguments]        env: SHARDS (default 8)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
n=${SHARDS:-8}; out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
SPLIT=tests/test_runs.py
uv run pytest -q --collect-only "$SPLIT" >"$out/ids" 2>&1 || { cat "$out/ids"; exit 1; }
mapfile -t ids < <(grep "^$SPLIT::" "$out/ids")
[[ ${#ids[@]} -gt 0 ]] || { echo "no test of $SPLIT was found"; exit 1; }
mapfile -t files < <(find tests -name 'test_*.py' ! -path "$SPLIT" -printf '%s %p\n' | sort -rn | cut -d' ' -f2-)
[[ ${#files[@]} -gt 0 ]] || { echo "no test files"; exit 1; }
pids=()
for ((k = 0; k < n && k < ${#files[@]}; k++)); do
  shard=(); for i in "${!files[@]}"; do ((i % n == k)) && shard+=("${files[$i]}"); done
  for i in "${!ids[@]}"; do ((i % n == k)) && shard+=("${ids[$i]}"); done
  uv run pytest -q "$@" "${shard[@]}" >"$out/$k" 2>&1 &
  pids+=($!)
done
bad=0
for k in "${!pids[@]}"; do
  if wait "${pids[$k]}"; then tail -n 1 "$out/$k"; else bad=1; echo "--- shard $k failed"; cat "$out/$k"; fi
done
exit $bad
