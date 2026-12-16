#!/usr/bin/env bash
# THE PROMOTION READ OF AN ARM'S FINAL CHECKPOINT (M13 Build 3; ADR-0135, second addendum).
# Reads of the network alone, each on iter-405's seeds and paired game for game with iter-405's arms on file. The
# defaults are the pin 08a27b571b's (ADR-0142): its jar, its two ability tables and iter-405's arms of the run
# era4-refs. The default stages are plain and precon; iter-405 has no Monte Carlo arm on this pin.
#   plain   against the plain heuristic, 2,500 games per seat on the 11-07 confirm's seeds. THE GATE:
#           the paired difference against iter-405 above 2 standard errors.
#   mc      against the Monte Carlo heuristic at 8 rounds, the same seeds (ADR-0129). Beside the gate. Run only
#           with STAGES and a REF_MC of the jar's pin.
#   precon  on held-out Commander precons with the extended card table, new cards on the no-card id row
#           (ADR-0130). Beside the gate.
# A paired loss of more than 2 standard errors on mc or precon holds the promotion for the user.
# Idempotent on relaunch (the .done markers). Report: $OUT/promo.md. A report cell that does not read (a score or
# a pairing, scripts/read_lib.sh) prints FAILED in the table and the script exits 4 without its DONE marker; the
# reads stay on disk and a relaunch recomputes the report. Exit 1 is a read that did not run. A read's arms are the
# ones its own report names, checked complete (scripts/read_arms.py).
# Launch:
#   uv run python -m anvil.runs launch --name m13-promo-<tag> --dir data/runs/m13-promo/<tag> --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/promo-<tag>*' --stall-min 120 \
#     -- bash scripts/m13_promo_read.sh <tag> <ckpt>
#   env: JAR, GAMES (per seat), WORKERS, STAGES, REPO, REF_PLAIN, REF_MC, REF_PC, ABIL, PC_ABIL
set -u
TAG=${1:?tag, e.g. ctl}; CKPT=${2:?final checkpoint path}
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"   # a worktree reads on its own tree
JAR=${JAR:-$REPO/data/runs/merge-20261215/forge-merge-20261215-final.jar}
GAMES=${GAMES:-2500}; WORKERS=${WORKERS:-24}; STAGES=${STAGES:-"plain precon"}
# the tables of the jar's era: a read on another pin passes its own (ABIL, PC_ABIL)
ABIL=${ABIL:-data/embeddings/abil-cf2ca6ba-m14-qwen3}; PC_ABIL=${PC_ABIL:-data/embeddings/abil-precon-m14-qwen3}
# iter-405's arms on file, on the pin 08a27b571b with its tables (the run era4-refs, 12-16). Arms of an earlier pin
# do not pair with a read on this one: on precons iter-405 itself reads -1.28 +/- 0.54pp against its arms of the
# pin 24598437de.
REF_PLAIN=${REF_PLAIN:-data/runs/promo-e4-i405arm-s0-20261215-232827,data/runs/promo-e4-i405arm-s1-20261215-232827}
# these Monte Carlo arms are the pin 24598437de's (ADR-0138) and pair with no read on a later jar: the stage is
# not in the default STAGES, and a Monte Carlo read on the current pin reads iter-405 first and passes its arms
REF_MC=${REF_MC:-data/runs/pamcckarm-s0-20261130-103806,data/runs/pamcckarm-s1-20261130-103806}
REF_PC=${REF_PC:-data/runs/promo-e4-i405-pcarm-s0-20261216-003103,data/runs/promo-e4-i405-pcarm-s1-20261216-003103}
PC=$REPO/data/runs/m13-precon; PC_VERSION=precon-620a4be5
OUT=${OUT_DIR:-$REPO/data/runs/m13-promo/$TAG}; mkdir -p "$OUT"
export ANVIL_EXTRA_JVM_OPTS="${ANVIL_EXTRA_JVM_OPTS:--Danvil.crash.trace=true}"
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }
# arms_of NAME STAMP SEED: the two seat arms of the final_read.py read NAME launched after the file STAMP
arms_of() { uv run python scripts/read_arms.py --read "$1" --after "$2" --seed-base "$3"; }
source scripts/read_lib.sh
# each prints one cell of the report, or prints nothing and returns 1 with the reason in the log
winrate() { winrate_cell "$1" "$2" "$OUT/$1.json" "$OUT/$1.err" || { log "score $1 FAILED (see $OUT/$1.err)" >&2; return 1; }; }
paired() { paired_cell "$OUT/$1.paired.txt" "$2" "$3" || { log "pairing $1 FAILED (see $OUT/$1.paired.txt)" >&2; return 1; }; }

log "promotion read: tag=$TAG ckpt=$CKPT jar=$JAR games=$GAMES/seat stages='$STAGES' abil=$ABIL pc_abil=$PC_ABIL"
[[ -f "$CKPT" ]] || { log "no checkpoint at $CKPT"; exit 2; }
# the marker says this launch's report read; one from an earlier launch does not outlive a rebuild
rm -f "$OUT/DONE"
bad=0
for s in $STAGES; do
  case "$s" in
    plain)
      if [[ ! -f "$OUT/plain.done" ]]; then
        log "plain: against the plain heuristic, seeds 20261107"
        touch "$OUT/plain.start"
        nice -n 19 uv run python scripts/final_read.py --ckpt "$CKPT" --name "promo-$TAG" --games "$GAMES" --games-per-pair 5 \
          --seed-base 20261107 --workers "$WORKERS" --port 50086 --servers 0 --jar "$JAR" --skip-ante \
          --server-args "--abilities $ABIL" >> "$OUT/plain.log" 2>&1 || { log "plain FAILED"; exit 1; }
        arms=$(arms_of "promo-$TAG" "$OUT/plain.start" 20261107) || { log "plain arms FAILED"; exit 1; }
        echo "$arms" > "$OUT/plain.done"
      fi ;;
    mc)
      # done is both markers: this stage's arms and the child's DONE, which it writes only after its report read.
      # With its games on disk and no DONE the child is run again and rebuilds its report alone.
      if [[ ! -f "$OUT/mc.done" || ! -f "$OUT/mc/DONE" ]]; then
        log "mc: against the Monte Carlo heuristic at 8 rounds, seeds 20261107"
        env ROUNDS=8 CKPT="$CKPT" ABIL="$ABIL" TAG="promo-$TAG-mc" OUT_DIR="$OUT/mc" JAR="$JAR" GAMES="$GAMES" WORKERS="$WORKERS" \
          PLAIN_ARMS="$(cat "$OUT/plain.done" 2>/dev/null || echo "$REF_PLAIN")" \
          ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true -Xmx3g" bash scripts/m13_mc.sh ckpt >> "$OUT/mc.log" 2>&1
        mrc=$?
        # 4 is the stage's report alone: its read is on disk and the reads after it still run. The stage is not
        # marked done, so a relaunch comes back to it.
        if [[ $mrc -eq 4 ]]; then log "mc report FAILED (see $OUT/mc.log)"; bad=1; rm -f "$OUT/mc.done"
        elif [[ $mrc -ne 0 ]]; then log "mc FAILED"; exit 1
        else cp "$OUT/mc/promo-$TAG-mc.done" "$OUT/mc.done" || { log "mc wrote no arms"; exit 1; }; fi
      fi ;;
    precon)
      if [[ ! -f "$OUT/precon.done" ]]; then
        PCK="$OUT/ckpt-$PC_VERSION-idnull.pt"
        if [[ ! -f "$PCK" ]]; then
          log "precon: extending the card table of $CKPT"
          uv run python scripts/m13_precon_table.py --ckpt "$CKPT" --names "$PC/precon-names.txt" --tag precon \
            --out-dir "$OUT" >> "$OUT/precon-table.log" 2>&1 || { log "precon table FAILED"; exit 1; }
          [[ -f "$PCK" ]] || { log "precon table wrote no $PCK"; exit 1; }
        fi
        log "precon: held-out precons, seeds 20261121"
        touch "$OUT/precon.start"
        nice -n 19 uv run python scripts/final_read.py --ckpt "$PCK" --name "promo-$TAG-pc" --games "$GAMES" --games-per-pair 5 \
          --seed-base 20261121 --workers "$WORKERS" --port 50086 --servers 0 --jar "$JAR" --skip-ante \
          --pairs-file "$PC/pairs.txt" --pool-version "$PC_VERSION" \
          --server-args "--abilities $PC_ABIL" >> "$OUT/precon.log" 2>&1 \
          || { log "precon FAILED"; exit 1; }
        arms=$(arms_of "promo-$TAG-pc" "$OUT/precon.start" 20261121) || { log "precon arms FAILED"; exit 1; }
        echo "$arms" > "$OUT/precon.done"
      fi ;;
    *) log "unknown stage $s"; exit 2 ;;
  esac
done

rows=()
for row in "plain:$REF_PLAIN" "mc:$REF_MC" "precon:$REF_PC"; do
  s=${row%%:*}; ref=${row#*:}
  [[ -f "$OUT/$s.done" ]] || continue
  a=$(cat "$OUT/$s.done")
  w=$(winrate "$s" "$a") || bad=1
  wr=$(winrate "$s-ref" "$ref") || bad=1
  p=$(paired "$s" "$a" "$ref") || bad=1
  rows+=("| $s | ${w:-FAILED} | ${wr:-FAILED} | ${p:-FAILED} |")
done
{
  echo "# Promotion read: $CKPT"
  echo
  echo "Network alone, $GAMES games per seat, jar $(basename "$JAR"). Each difference is paired game for game with iter-405's arm on file."
  echo
  echo "| read | this checkpoint | iter-405 on file | paired difference |"
  echo "|---|---|---|---|"
  [[ ${#rows[@]} -eq 0 ]] || printf '%s\n' "${rows[@]}"
} > "$OUT/promo.md" 2>&1 || { log "promo.md could not be written"; bad=1; }
cat "$OUT/promo.md" | tee -a "$OUT/queue.log"
[[ $bad -eq 0 ]] || { log "promotion read FAILED: a report cell did not read; the reads are on disk, relaunch for the report"; exit 4; }
log "promotion read done"; echo OK > "$OUT/DONE"
