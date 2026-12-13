#!/usr/bin/env bash
# The scorer pilot's fit (registry O-071; docs/design/v2-scorer-pilot.md; arm docs/data/arms/v2-scorer-pilot.yaml).
# A held run to 93,000 steps, then three branches annealed over 3,000 steps from steps 21,000, 45,000 and
# 93,000: the checkpoints the pilot reads, with 24,000, 48,000 and 96,000 steps behind them.
# Stores: the eight onp405 stores, the sixteen v2t405 self-play stores, and the eight v2t405 heuristic stores
# read on the model's seat. Each stage resumes or is skipped when its output exists.
#   uv run python -m anvil.runs launch --name v2-scorer-fit --dir data/training/v2-scorer-pilot \
#       --launched-by '<name> [<ref>]' -- bash scripts/v2_scorer_fit.sh
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${OUT:-data/training/v2-scorer-pilot}
TEACHER=data/training/big-run/iter-405/train/last.pt
ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
STORES=""
for d in data/trajectories/onp405-[0-7]-* data/trajectories/v2t405-self*; do STORES+="$d,"; done
for d in data/trajectories/v2t405-h0x*; do STORES+="$d:0,"; done
for d in data/trajectories/v2t405-h1x*; do STORES+="$d:1,"; done
# EXTRA_STORES (comma-separated, each with its own :seat) adds stores, and EXPECT is the count that must be found.
STORES+="${EXTRA_STORES:-}"
n=$(tr ',' '\n' <<<"$STORES" | grep -c .)
[ "$n" -eq "${EXPECT:-32}" ] || { echo "expected ${EXPECT:-32} stores, found $n" >&2; exit 2; }
fit() { uv run python -m anvil.training.scorer_distill --teacher "$TEACHER" --abilities "$ABIL" --stores "$STORES" "$@"; }

mkdir -p "$OUT"
[ -f "$OUT/hold/eval.json" ] || fit --out "$OUT/hold" --steps 93000 --save-at 21000,45000 --resume
for pair in 21000:b24k 45000:b48k 93000:b96k; do
  s=${pair%%:*}; b=${pair##*:}
  init="$OUT/hold/step-$s.pt"; [ "$s" -eq 93000 ] && init="$OUT/hold/last.pt"
  [ -f "$OUT/$b/eval.json" ] || fit --out "$OUT/$b" --init "$init" --steps $((s + 3000)) --decay-steps 3000 --eval-every 3000
done
echo "== fit done $(date +%H:%M:%S)"
