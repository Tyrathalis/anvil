#!/usr/bin/env bash
# The whole test suite in shards that run side by side, each file in exactly one. Exits 1 if any shard fails, and
# prints the output of each that did. Threads are capped, since every shard would otherwise take all the cores.
# The tests of WAITS, a file that mostly waits, are dealt one by one over five shards of their own, which cost little
# processor time; those of SLOW, a file of many slow tests, are dealt over the others.
#   bash scripts/pytest_shards.sh [pytest arguments]        env: SHARDS (default 8)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
n=${SHARDS:-8}; out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
WAITS=tests/test_runs.py; SLOW=tests/test_v2_bar.py; w=5
uv run pytest -q --collect-only "$WAITS" "$SLOW" >"$out/ids" 2>&1 || { cat "$out/ids"; exit 1; }
mapfile -t waits < <(grep "^$WAITS::" "$out/ids"); mapfile -t slow < <(grep "^$SLOW::" "$out/ids")
[[ ${#waits[@]} -ge $w && ${#slow[@]} -gt 0 ]] || { echo "too few tests of $WAITS or $SLOW were found"; exit 1; }
mapfile -t files < <(find tests -name 'test_*.py' ! -path "$WAITS" ! -path "$SLOW" -printf '%s %p\n' | sort -rn | cut -d' ' -f2-)
[[ ${#files[@]} -gt 0 ]] || { echo "no test files"; exit 1; }
pids=()
start() { uv run pytest -q "${args[@]}" "$@" >"$out/${#pids[@]}" 2>&1 & pids+=($!); }
args=("$@")
for ((k = 0; k < n && k < ${#files[@]}; k++)); do
  shard=(); for i in "${!files[@]}"; do ((i % n == k)) && shard+=("${files[$i]}"); done
  for i in "${!slow[@]}"; do ((i % n == k)) && shard+=("${slow[$i]}"); done
  start "${shard[@]}"
done
for ((k = 0; k < w; k++)); do
  shard=(); for i in "${!waits[@]}"; do ((i % w == k)) && shard+=("${waits[$i]}"); done
  start "${shard[@]}"
done
bad=0
for k in "${!pids[@]}"; do
  if wait "${pids[$k]}"; then tail -n 1 "$out/$k"; else bad=1; echo "--- shard $k failed"; cat "$out/$k"; fi
done
exit $bad
