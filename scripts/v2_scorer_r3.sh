#!/usr/bin/env bash
# THE SCORER PILOT'S THIRD ROUND, THE DRIFT ROUND (registry O-071; arm docs/data/arms/v2-scorer-pilot-r3.yaml).
# The second round's 96,000 checkpoint agrees with its teacher 2.32 points less on its own games than on the
# teacher's. This round adds the student's own games, labelled by the teacher as every store is, and changes
# nothing else. In order:
#   gen    the second round's 96,000 checkpoint plays 3,840 games sampled at temperature 1 on a seed base no
#          store uses: six self-play stores, one with it in seat 0 against the plain heuristic and one in seat 1
#          (the teacher stores' three-to-one mix), through scripts/v2_scorer_gen.sh.
#   fit    the same fit from scratch on the 32 teacher stores and these 8 (scripts/v2_scorer_fit.sh).
#   orig   the new 96,000 checkpoint's held-out tables on the 32 teacher stores alone, to set beside round two's.
#   reads  the three paired plain reads, the 96,000 first, each also paired with iter-405 without the carry and
#          with the second round's arm of the same budget.
# Idempotent on relaunch (the .done markers and the stages' own). A paired comparison that fails is printed as
# FAILED, the stages after it still run, and the script exits 1 (scripts/read_lib.sh). A read's own report is
# treated the same way.
# Launch:
#   uv run python -m anvil.runs launch --name v2-scorer-r3 --dir data/runs/v2-scorer/r3 \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/v2s96-*' --watch 'data/trajectories/v2s96-*' \
#     --watch 'data/training/v2-scorer-pilot-r3' --watch 'data/runs/promo-v3r-*' --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_scorer_r3.sh
set -u
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
D=$REPO/data/runs/v2-scorer/r3; mkdir -p "$D"
JAR=$REPO/data/runs/fb-pair-proof-20261210/forge-fbpair-2d10c8b369.jar
ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
TEACHER=data/training/big-run/iter-405/train/last.pt
STUDENT=data/training/v2-scorer-pilot-r2/b96k/last.pt
NEW=data/training/v2-scorer-pilot-r3
NC=$(cat data/runs/v2-scorer/diag/carry.done)
source scripts/read_lib.sh

if [[ ! -f "$D/gen.done" ]]; then
  echo "== gen: the second round's 96,000 checkpoint plays its own games $(date +%T)"
  GEN_DIR=$D/gen PREFIX=v2s96 CKPT=$STUDENT SELF=6 HEUR=1 SEED=20270412 PORT=50340 JAR=$JAR bash scripts/v2_scorer_gen.sh \
    || { echo "FAILED gen"; exit 1; }
  touch "$D/gen.done"
fi
EXTRA=""
for d in data/trajectories/v2s96-self*; do EXTRA+="$d,"; done
for d in data/trajectories/v2s96-h0x*; do EXTRA+="$d:0,"; done
for d in data/trajectories/v2s96-h1x*; do EXTRA+="$d:1,"; done

echo "== fit $(date +%T)"
OUT=$NEW EXTRA_STORES=$EXTRA EXPECT=40 bash scripts/v2_scorer_fit.sh || { echo "FAILED fit"; exit 1; }

if [[ ! -f "$NEW/b96k-orig/eval.json" ]]; then
  ORIG=""
  for d in data/trajectories/onp405-[0-7]-* data/trajectories/v2t405-self*; do ORIG+="$d,"; done
  for d in data/trajectories/v2t405-h0x*; do ORIG+="$d:0,"; done
  for d in data/trajectories/v2t405-h1x*; do ORIG+="$d:1,"; done
  uv run python -m anvil.training.scorer_distill --teacher "$TEACHER" --abilities "$ABIL" --eval-only "$NEW/b96k/last.pt" \
    --stores "$ORIG" --split val --out "$NEW/b96k-orig" > "$D/orig-eval.log" 2>&1 || { echo "FAILED orig eval"; exit 1; }
fi

for b in b96k b48k b24k; do
  STAGES=plain OUT_DIR=$D/$b bash scripts/m13_promo_read.sh "v3r-$b" "$NEW/$b/last.pt"; prc=$?
  # 4 is the read's report alone (scripts/m13_promo_read.sh): the arms are on disk and the reads after it still run
  if [[ $prc -eq 4 ]]; then pair_failed "the report of read $b"; elif [[ $prc -ne 0 ]]; then echo "FAILED read $b"; exit 1; fi
  A=$(cat "$D/$b/plain.done")
  : > "$D/$b/extra.paired.txt"
  pair_into "$D/$b/extra.paired.txt" "$b minus iter-405 without the carry" "$A" "$NC"
  pair_into "$D/$b/extra.paired.txt" "$b minus the second round's $b" "$A" "$(cat data/runs/v2-scorer/r2/$b/plain.done)"
  cat "$D/$b/extra.paired.txt"
done
pairs_ok || exit 1
echo "r3 done $(date +%T)"
