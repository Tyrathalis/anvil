#!/usr/bin/env bash
# Compress every census.jsonl under the given run directories in place
# (registry item O-058; the M13 stale-data pass, docs/ops/stale-data-pass-2026-12-10.md).
#
# Each file becomes census.jsonl.zst beside it. The original is removed only
# after the compressed file passes zstd's integrity test, so an interrupted
# run leaves every census readable in one form or the other and can be rerun.
# Read a compressed census with `zstdcat <file>` or Python's zstandard.
#
# Usage: scripts/census_compress.sh <log-dir> <run-dir>...
set -u
LOG="$1"; shift
mkdir -p "$LOG"
JOBS="${CENSUS_JOBS:-28}"
LEVEL="${CENSUS_LEVEL:-12}"

before=$(df --output=used -B1 "$1" | tail -1)
find "$@" -type f -name census.jsonl -print0 > "$LOG/files.list"
n=$(tr -cd '\0' < "$LOG/files.list" | wc -c)
echo "$(date -Is) $n census files under $# run directories; level $LEVEL, $JOBS jobs" | tee "$LOG/run.log"

xargs -0 -a "$LOG/files.list" -P "$JOBS" -n 64 bash -c '
  level="$0"
  for f; do
    if zstd "-$level" -q -f "$f" -o "$f.zst" && zstd -tq "$f.zst"; then
      rm -- "$f"
    else
      echo "FAIL $f"
    fi
  done' "$LEVEL" > "$LOG/failures.log" 2>&1

left=$(find "$@" -type f -name census.jsonl | wc -l)
done_n=$(find "$@" -type f -name census.jsonl.zst | wc -l)
fails=$(grep -c . "$LOG/failures.log")
after=$(df --output=used -B1 "$1" | tail -1)
echo "$(date -Is) compressed $done_n, uncompressed left $left, failure lines $fails, freed $(( (before - after) / 1073741824 )) GiB" | tee -a "$LOG/run.log"
[ "$left" -eq 0 ] && [ "$fails" -eq 0 ]
