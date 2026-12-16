#!/usr/bin/env bash
# THE REFERENCES RE-READ ON THE PIN 08a27b571b (ADR-0142, consequences; the user, 12-15: no bar is set).
# Four reads, network alone, 2,500 games a seat each, on the references' own seeds (20261107 plain, 20261121
# held-out precons), the pin's jar and the tables extended for it:
#   i405   big-run/iter-405, plain and precon. Its report pairs each leg with iter-405's arms of the pin
#          24598437de, on the same seeds: that difference is what the boundary moved, not a difference of strength.
#   avg5   m13-nosearch/avg-169-173 (the checkpoint of record), plain and precon, each paired with i405's arms above.
# The fork checkout must sit at the jar's commit for the whole run: workers play its card scripts (O-101).
# Idempotent on relaunch (scripts/m13_promo_read.sh's markers). Reports: $OUT/{i405,avg5}/promo.md.
# Launch:
#   uv run python -m anvil.runs launch --name era4-refs --dir data/runs/era4-refs --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/promo-e4-*' --stall-min 120 \
#     -- bash scripts/era4_refs_chain.sh
set -u
REPO=/home/tyrathalis/Everything/Projects/Anvil; cd "$REPO"
OUT=$REPO/data/runs/era4-refs; mkdir -p "$OUT"
M=$REPO/data/runs/merge-20261215
export JAR=$M/forge-merge-20261215-final.jar
export ABIL=data/embeddings/abil-cf2ca6ba-m14-qwen3 PC_ABIL=data/embeddings/abil-precon-m14-qwen3
export STAGES="plain precon"
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
at_pin() {
  local want head
  want=$(cut -c1-10 "$M/forge-merge-20261215-final.commit"); head=$(git -C "$REPO/../forge" rev-parse --short=10 HEAD)
  [[ "$want" == "$head" && -z "$(git -C "$REPO/../forge" status --porcelain)" ]] || { log "the fork checkout is at $head, not clean at $want"; return 1; }
}
rm -f "$OUT/DONE"
log "era-4 references: jar=$JAR abil=$ABIL pc_abil=$PC_ABIL"
at_pin || exit 2
for f in "$JAR" "$ABIL.safetensors" "$PC_ABIL.safetensors"; do [[ -f "$f" ]] || { log "missing $f"; exit 2; }; done

OUT_DIR=$OUT/i405 bash scripts/m13_promo_read.sh e4-i405 data/training/big-run/iter-405/train/last.pt
rc=$?
# 4 is the report alone (the pairing with the old pin's arms): the reads are on disk and the next pass needs only them
[[ $rc -eq 0 || $rc -eq 4 ]] || { log "i405 FAILED rc=$rc"; exit 1; }
[[ -f "$OUT/i405/plain.done" && -f "$OUT/i405/precon.done" ]] || { log "i405 wrote no arms"; exit 1; }
at_pin || exit 2

REF_PLAIN=$(cat "$OUT/i405/plain.done") REF_PC=$(cat "$OUT/i405/precon.done") OUT_DIR=$OUT/avg5 \
  bash scripts/m13_promo_read.sh e4-avg5 data/training/m13-nosearch/avg-169-173/last.pt
rc2=$?
[[ $rc2 -eq 0 ]] || { log "avg5 FAILED rc=$rc2"; exit 1; }
at_pin || exit 2
log "era-4 references done (i405 report rc=$rc)"; echo OK > "$OUT/DONE"
