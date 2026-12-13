#!/usr/bin/env bash
# THE SCORER PILOT'S SECOND ROUND (registry O-080; arm docs/data/arms/v2-scorer-pilot-r2.yaml).
# The first fit's student was served confirmTrigger and never trained on it. In order:
#   cy     the first fit's 96,000 checkpoint read with every confirmTrigger answered yes (the server's
#          --confirm-yes), on the plain read's 5,000 games: what the missing decision cost.
#   fit    the same fit with confirmTrigger in the trainer (scripts/v2_scorer_fit.sh, OUT=...-r2).
#   reads  the three paired plain reads of the new branches (scripts/m13_promo_read.sh, plain stage).
# Idempotent on relaunch (the .done markers and the stages' own). A paired comparison that fails is printed as
# FAILED, the stages after it still run, and the script exits 1 (scripts/read_lib.sh). A read's own report is
# treated the same way.
# Launch:
#   uv run python -m anvil.runs launch --name v2-scorer-r2 --dir data/runs/v2-scorer/r2 \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/training/v2-scorer-pilot-r2' \
#     --watch 'data/runs/promo-v2s-b96kcy*' --watch 'data/runs/promo-v2r-*' --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_scorer_r2.sh
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
D=$REPO/data/runs/v2-scorer/r2; mkdir -p "$D"
JAR=$REPO/data/runs/fb-pair-proof-20261210/forge-fbpair-2d10c8b369.jar
ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
NEW=data/training/v2-scorer-pilot-r2
REF=data/runs/promo-i405pinarm-s0-20261130-195845,data/runs/promo-i405pinarm-s1-20261130-195845
NC=$(cat data/runs/v2-scorer/diag/carry.done)
source scripts/read_lib.sh

if [[ ! -f "$D/cy.done" ]]; then
  echo "== cy: the first 96,000 checkpoint with confirmTrigger answered yes $(date +%T)"
  touch "$D/cy.start"
  nice -n 19 uv run python scripts/final_read.py --ckpt data/training/v2-scorer-pilot/b96k/last.pt --name promo-v2s-b96kcy \
    --games 2500 --games-per-pair 5 --seed-base 20261107 --workers 24 --port 50086 --servers 0 --jar "$JAR" --skip-ante \
    --server-args "--abilities $ABIL --confirm-yes" >> "$D/cy.log" 2>&1 || { echo "FAILED cy read"; exit 1; }
  arms=$(uv run python scripts/read_arms.py --read promo-v2s-b96kcy --after "$D/cy.start" --seed-base 20261107) \
    || { echo "FAILED cy arms"; exit 1; }
  echo "$arms" > "$D/cy.done"
fi
CY=$(cat "$D/cy.done")
: > "$D/cy.paired.txt"
pair_into "$D/cy.paired.txt" "confirm-yes minus the first 96,000 read" "$CY" "$(cat data/runs/v2-scorer/reads/b96k/plain.done)"
pair_into "$D/cy.paired.txt" "confirm-yes minus iter-405 without the carry" "$CY" "$NC"
pair_into "$D/cy.paired.txt" "confirm-yes minus iter-405 on file" "$CY" "$REF"
cat "$D/cy.paired.txt"

echo "== fit $(date +%T)"
OUT=$NEW bash scripts/v2_scorer_fit.sh || { echo "FAILED fit"; exit 1; }

for b in b96k b48k b24k; do
  STAGES=plain OUT_DIR=$D/$b bash scripts/m13_promo_read.sh "v2r-$b" "$NEW/$b/last.pt"; prc=$?
  # 4 is the read's report alone (scripts/m13_promo_read.sh): the arms are on disk and the reads after it still run
  if [[ $prc -eq 4 ]]; then pair_failed "the report of read $b"; elif [[ $prc -ne 0 ]]; then echo "FAILED read $b"; exit 1; fi
  : > "$D/$b/nocarry.paired.txt"
  pair_into "$D/$b/nocarry.paired.txt" "$b minus iter-405 without the carry" "$(cat "$D/$b/plain.done")" "$NC"
  cat "$D/$b/nocarry.paired.txt"
done
pairs_ok || exit 1
echo "r2 done $(date +%T)"
