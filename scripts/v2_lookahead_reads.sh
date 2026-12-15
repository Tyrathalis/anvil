#!/usr/bin/env bash
# THE LOOKAHEAD PILOT'S STRENGTH READS (docs/design/v2-lookahead-pilot.md, "The reads" and "The lines"; arm
# docs/data/arms/v2-lookahead-pilot.yaml). Every read is network alone, greedy, without the carry, on the
# generation's jar, against the plain heuristic. In order:
#   ref     iter-405 on the evaluation schedule at seed bases 20270511 and 20270512, 2,500 games a seat each
#           (5,000 a base). Read once and shared by both doses.
#   dose    each dose's served checkpoint on the same seeds.
#   lines   each dose minus iter-405, paired by game, each base printed apart and pooled, the by-game error with
#           the matchup-clustered error beside it (scripts/lookahead_reads.py paired); then the lines over the doses
#           (lines 2 to 4): pass at +1.0pp or more, fail when every dose read is under +0.3pp, unclear otherwise.
#   h2h     run only if the better-reading dose reads +0.3pp or more: it against iter-405 at one table, 5,000 games
#           a seating, seed base 20270513 (scripts/h2h_read.py); line 5 read on it (t under -2 suspends a pass, a
#           score at or under one half is said aloud). It decides nothing by itself.
#   precon  run only on a pass: the passing dose (the better if both pass) minus iter-405 on the held-out precons,
#           1,000 games a seat (2,000 pairs), seed base 20270516, each with its card table extended
#           (scripts/m13_precon_table.py, new cards on the no-card id row, as scripts/m13_promo_read.sh reads
#           precons). Reported beside the pass (line 6).
#   double  not in the default stages: line 4's doubling, when the user chooses it. DOUBLE=<tag> names the better
#           dose; it and iter-405 play bases 20270514 and 20270515, and the dose's paired read over the four bases
#           (20,000 pairs) is judged on lines 2 and 3. There is no second doubling.
# The decision is made in one place, scripts/lookahead_reads.py decide, and recomputed from verified evidence at
# every stage that acts on it: line 1 and the fit's training runs from the generation's completion (GEN_DIR,
# T2_DIR); the production fit's doses (FIT: its contract, each selection, chosen evaluation and checkpoint by
# content); each dose's shakedown (SHAKE_DIR: its DONE's digests, the doses it read, the teacher's and each dose's
# arms through their completion records, each report of those arms with its verdict file's verdict); the strength
# arms of each dose that went on, through their completion records, paired anew with the teacher's; the lines
# over them (lines 2 to 4, in the plan's tie order T05 then T025); the one doubling its record (doubled.json) binds to those lines; and
# line 5 from the full head to head report. A dose the fit dropped is named dropped with the selection's reason; a
# dose its shakedown stopped is named stopped with the stops it met; neither is a measured loss. No dose read is
# an outcome (no reference is played). Line 3 is read on the doses that were read, an interpretation of "both
# doses" the user agreed 12-14 (the plan, under its lines). lines.json and final.json are what it wrote last; a
# stage removes the decision before it changes the evidence and writes it anew after, so a stale decision never
# stands. The head to head runs only when the lines call for it, on the frozen recipe (5,000 games a seating, five
# a pair, its seed base), bound to its queue (scripts/h2h_read.py --resume); a pass whose head to head is due
# waits for it before the precon read. The precon read extends each table from the checkpoint the decision names,
# each extension bound by its record (source and output by content, the table's version and inputs), and checks
# the held-out precon decks installed as their copies. Each read is checked against its own manifest
# (scripts/lookahead_reads.py verify) before it is marked done.
# Exit codes are scripts/v2_lookahead_lib.sh's: 0 done, 1 a failure, 3 stopped (a STOP between stages or reaching a
# read; a pause only when `anvil.runs pause` wrote it), 4 a report that did not read. The same command resumes.
# Launch:
#   uv run python -m anvil.runs launch --name la-reads --dir data/runs/lookahead-pilot/reads --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/lard*' --watch 'data/runs/la-h2h*' \
#     --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_lookahead_reads.sh
#   the doubling: ... -- env DOUBLE=T05 STAGES="double precon" bash scripts/v2_lookahead_reads.sh
#   env: FIT (the fit grid's directory), SHAKE_DIR, GEN_DIR, T2_DIR, STAGES ("ref dose lines h2h precon"), DOUBLE,
#   WORKERS, PORT, JAR.
set -u -o pipefail
# These reads, their head to head, precon read and doubling are the pilot's alone: another round's strength read
# is its own driver's (the second round's is scripts/v2_lookahead_round2_reads.sh).
if [[ -n ${LOOKAHEAD_ARM:-} && $LOOKAHEAD_ARM != v2-lookahead-pilot ]]; then
  echo "scripts/v2_lookahead_reads.sh is the pilot's; LOOKAHEAD_ARM selects $LOOKAHEAD_ARM"; exit 2
fi
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
PY=${PY:-"uv run python"}
FIT=${FIT:-$REPO/data/runs/lookahead-pilot/fit}
D=${OUT_DIR:-$REPO/data/runs/lookahead-pilot/reads}
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
fence_round "$D" "${CHAIN_DIR:-}"   # before the directory is made: another round's is never written
mkdir -p "$D"
SHAKE_DIR=${SHAKE_DIR:-$REPO/data/runs/lookahead-pilot/shakedown}
GEN_DIR=${GEN_DIR:-$REPO/data/runs/lookahead-pilot/gen}; T2_DIR=${T2_DIR:-$REPO/data/runs/lookahead-pilot/t2}
STAGES=${STAGES:-"ref dose lines h2h precon"}
BASES="20270511 20270512"; H2H_BASE=20270513; DOUBLE_BASES="20270514 20270515"; PC_BASE=20270516
GAMES=${GAMES:-2500}; GPP=${GPP:-5}; WORKERS=${WORKERS:-24}; PORT=${PORT:-50336}; H2H_PORT=${H2H_PORT:-50340}
H2H_GAMES=5000; H2H_GPP=5   # the frozen head to head (arm file, seeds.head_to_head); line 5 refuses any other
PC_GAMES=${PC_GAMES:-1000}; PC_GPP=${PC_GPP:-2}; SERVERS=0
PAIRS=data/runs/d5arm-d0-s0-20260714-143546/pairs.txt
JAR=${JAR:-$REPO/data/runs/optid-proof-20261213/forge-optid-a56adb3c27.jar}
JAR_SHA=${JAR_SHA:-cb9b6c55555a6a32988c6e31ed91ae6b850db5c4f434f7f3c81904f5b4693277}
TEACHER=${TEACHER:-data/training/big-run/iter-405/train/last.pt}
ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
PC=data/runs/m13-precon; PC_VERSION=precon-620a4be5; PC_ABIL=data/embeddings/abil-precon-m13-qwen3
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true"
QUIET_FLAG=(); [[ -n ${QUIET:-} ]] && QUIET_FLAG=(--quiet)
PRODUCTION=1
preflight
jget() { $PY -c 'import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2]); print("" if v is None else v)' "$1" "$2"; }

$PY scripts/lookahead_reads.py decks --pairs "$PAIRS" >> "$D/queue.log" 2>&1 \
  || { log "the decks are not installed as the pool built them (see $D/queue.log)"; exit 1; }

# ---- the doses: the fit's, as the shakedown read them; read (go), stopped (stopped), dropped (the selection) ----
$PY scripts/lookahead_reads.py doses --fit "$FIT" --teacher-ckpt "$TEACHER" --gen "$GEN_DIR" --t2 "$T2_DIR" \
  --out "$D/doses.json" > /dev/null 2>>"$D/queue.log" \
  || { log "the fit's selections under $FIT do not read as the production fit's (see $D/queue.log)"; exit 1; }
OUTCOMES=$($PY scripts/lookahead_reads.py shakedown-check --shake "$SHAKE_DIR" --doses "$D/doses.json" \
  --teacher-ckpt "$TEACHER" 2>>"$D/queue.log") \
  || { log "the shakedown in $SHAKE_DIR is not done on these doses (see $D/queue.log)"; exit 1; }
declare -A CK=()
ORDER=(); READ=()
while read -r kind tag rest <&3; do
  ORDER+=("$tag")
  case $kind in
    go) CK[$tag]=$rest; READ+=("$tag") ;;
    stopped) log "$tag: stopped at its shakedown ($rest): not read, which is not a measured loss" ;;
    dropped) log "$tag: dropped at the fit's selection ($rest)" ;;
    *) log "the shakedown's outcomes do not read: $kind $tag $rest"; exit 1 ;;
  esac
done 3<<< "$OUTCOMES"

strength_manifest() {  # strength_manifest KEY STAGE ROLE BASE CKPT
  write_manifest "$1.manifest.json" "$2" "$3" "$PAIRS" "$4" "$GAMES" "$GPP" "$5" "$ABIL" "" "--abilities $ABIL --no-carry"
}
plain() {  # plain TAG CKPT BASE STAGE: network alone on the schedule
  local key=$D/$1-$3
  local role=dose; [[ $1 == 405 ]] && role=teacher
  strength_manifest "$key" "$4" "$role" "$3" "$2"
  run_read "$key" "lard$1-${3: -2}" "$3" "$2" "$key.manifest.json" 0 --games "$GAMES" --games-per-pair "$GPP" \
    --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PAIRS" "--server-args=--abilities $ABIL --no-carry"
}
arms_over() {  # arms_over KEY CKPT NAME BASE...: the reads' run dirs, comma-joined, each through its completion record
  local key=$1 ckpt=$2 name=$3 out="" b; shift 3
  for b in "$@"; do
    done_for "$D/$key-$b" "$ckpt" "$name-${b: -2}" plain "$D/$key-$b.manifest.json" \
      || { log "$key at $b is not done for $ckpt"; exit 1; }
    out+="$(cat "$D/$key-$b.done"),"
  done
  echo "${out%,}"
}
commas() { local IFS=,; echo "$*"; }
decide_now() {  # the decision, recomputed from its evidence into lines.json and final.json; none stands on a failure
  $PY scripts/lookahead_reads.py decide --reads "$D" --shake "$SHAKE_DIR" --fit "$FIT" --teacher-ckpt "$TEACHER" \
    --gen "$GEN_DIR" --t2 "$T2_DIR" 2>&1 | tee -a "$D/queue.log" \
    || { log "the decision did not recompute from its evidence (see $D/queue.log)"; rm -f "$D/lines.json" "$D/final.json"; return 1; }
}

log "reads: read ${READ[*]:-none}; order ${ORDER[*]}; stages '$STAGES'"
bad=0
for s in $STAGES; do
  stop_check "stage $s"
  case "$s" in
    ref)
      [[ ${#READ[@]} -gt 0 ]] || { log "ref: no dose is read, so no reference is played"; continue; }
      for b in $BASES; do plain 405 "$TEACHER" "$b" strength; done ;;
    dose) for tag in "${READ[@]}"; do for b in $BASES; do plain "$tag" "${CK[$tag]}" "$b" strength; done; done ;;
    lines)
      rm -f "$D/lines.json" "$D/final.json"; lbad=0
      for tag in "${READ[@]}"; do
        # each dose's pairing printed for the record; the decision pairs the arms anew
        # shellcheck disable=SC2086
        A=$(arms_over "$tag" "${CK[$tag]}" "lard$tag" $BASES) && B=$(arms_over 405 "$TEACHER" lard405 $BASES) \
          || { log "pairing $tag: its arms are not done"; lbad=1; continue; }
        $PY scripts/lookahead_reads.py paired --a "$A" --b "$B" \
          --bases "$(commas $BASES)" --line dose --title "$tag minus iter-405" --out "$D/$tag.paired.json" \
          > "$D/$tag.paired.txt" 2>&1 || { log "pairing $tag did not read (see $D/$tag.paired.txt)"; lbad=1; continue; }
        tee -a "$D/queue.log" < "$D/$tag.paired.txt"
      done
      if [[ $lbad -ne 0 ]]; then log "lines: a pairing did not read; no lines"; bad=1; continue; fi
      decide_now || bad=1 ;;
    h2h)
      # the decision without line 5 first: a head to head stands only once it is read again below
      rm -f "$D/h2h.json" "$D/h2h-report.json" || { log "h2h: the old line 5 cannot be removed"; exit 1; }
      decide_now || { bad=1; continue; }
      if [[ $(jget "$D/lines.json" h2h) != True ]]; then log "h2h: the better dose reads under +0.3pp; not run"; continue; fi
      better=$(jget "$D/lines.json" better); ck=${CK[$better]}
      name=la-h2h-$(sha_of "$ck" | cut -c1-8)   # bound to its queue by identity; one name a checkpoint
      report=data/runs/$name-h2h.json
      log "h2h: $better ($ck) against iter-405, seed base $H2H_BASE, as $name"
      rc=0
      $PY scripts/h2h_read.py --a "$ck" --b "$TEACHER" --name "$name" --games "$H2H_GAMES" --games-per-pair "$H2H_GPP" \
        --seed-base "$H2H_BASE" --workers "$WORKERS" --port "$H2H_PORT" --jar "$JAR" --pairs-file "$PAIRS" \
        "--server-args=--abilities $ABIL --no-carry" --resume --pause-exit 3 >> "$D/h2h.log" 2>&1 || rc=$?
      [[ $rc -eq 3 ]] && { log "h2h stopped with games to play (exit 3); the same command resumes"; exit 3; }
      [[ $rc -eq 0 ]] || { log "h2h FAILED (rc $rc; see $D/h2h.log)"; exit 1; }
      $PY scripts/lookahead_reads.py h2h --report "$report" --dose "$better" --a "$ck" --b "$TEACHER" --out "$D/h2h.json" \
        | tee -a "$D/queue.log" \
        || { log "line 5 did not read"; rm -f "$D/h2h.json"; bad=1; continue; }
      cp "$report" "$D/h2h-report.json.tmp" && mv "$D/h2h-report.json.tmp" "$D/h2h-report.json" \
        || { log "h2h: the report could not be copied"; rm -f "$D/h2h-report.json.tmp"; exit 1; }
      decide_now || { rm -f "$D/h2h-report.json" "$D/h2h.json"; bad=1; } ;;
    precon)
      decide_now || { bad=1; continue; }
      if [[ $(jget "$D/final.json" precon) != True ]]; then log "precon: the decision is not a pass ready for it; not run"; continue; fi
      $PY scripts/lookahead_reads.py decks --pairs "$PC/pairs.txt" --source-dir "$PC/decks" >> "$D/queue.log" 2>&1 \
        || { log "precon: the held-out precon decks are not installed as their copies (see $D/queue.log)"; exit 1; }
      better=$(jget "$D/final.json" dose)
      rm -f "$D/precon.paired.json"
      for pair in "405=$TEACHER" "$better=${CK[$better]}"; do
        tag=${pair%%=*}; ckpt=${pair#*=}; out=$D/precon-$tag; pck=$out/ckpt-$PC_VERSION-idnull.pt
        ext=(--out-dir "$out" --source "$ckpt" --version "$PC_VERSION" --names "$PC/precon-names.txt")
        if [[ -f $pck ]]; then
          # an extended table is reused only under its record: this source and this output, by content
          $PY scripts/lookahead_reads.py extension-check "${ext[@]}" >> "$D/queue.log" 2>&1 \
            || { log "precon: $pck is not bound to $ckpt by its extension record; move $out aside"; exit 1; }
        else
          mkdir -p "$out"; rm -f "$out/extension.json"
          $PY scripts/m13_precon_table.py --ckpt "$ckpt" --names "$PC/precon-names.txt" --tag precon --out-dir "$out" \
            >> "$out/table.log" 2>&1 || { log "precon table of $tag FAILED"; exit 1; }
          [[ -f $pck ]] || { log "precon table wrote no $pck"; exit 1; }
          $PY scripts/lookahead_reads.py extension-mark "${ext[@]}" >> "$D/queue.log" 2>&1 \
            || { log "precon: the extension record of $tag could not be written"; exit 1; }
        fi
        key=$D/pc$tag-$PC_BASE
        write_manifest "$key.manifest.json" precon dose "$PC/pairs.txt" "$PC_BASE" "$PC_GAMES" "$PC_GPP" "$pck" "$PC_ABIL" "" \
          "--abilities $PC_ABIL --no-carry"
        run_read "$key" "lardpc$tag-${PC_BASE: -2}" "$PC_BASE" "$pck" "$key.manifest.json" 0 --games "$PC_GAMES" \
          --games-per-pair "$PC_GPP" --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PC/pairs.txt" \
          --pool-version "$PC_VERSION" "--server-args=--abilities $PC_ABIL --no-carry"
      done
      $PY scripts/lookahead_reads.py precon --reads "$D" --shake "$SHAKE_DIR" --fit "$FIT" --teacher-ckpt "$TEACHER" \
        --gen "$GEN_DIR" --t2 "$T2_DIR" --out "$D/precon.paired.json" | tee -a "$D/queue.log" \
        || { log "the precon pairing did not read"; rm -f "$D/precon.paired.json"; bad=1; } ;;
    double)
      tag=${DOUBLE:?DOUBLE names the better dose}
      # the decision is withdrawn first; the doubling is chosen on the lines as they recompute (unclear, this
      # dose the better) and recorded bound to them, or on a relaunch its record is checked against them again
      rm -f "$D/lines.json" "$D/final.json" "$D/precon.paired.json" "$D/doubled.paired.json" || exit 1
      $PY scripts/lookahead_reads.py double-mark --reads "$D" --shake "$SHAKE_DIR" --fit "$FIT" --teacher-ckpt "$TEACHER" \
        --gen "$GEN_DIR" --t2 "$T2_DIR" --tag "$tag" 2>&1 | tee -a "$D/queue.log" \
        || { log "double: $tag is not eligible for the one doubling on the lines as they recompute (see $D/queue.log)"; exit 1; }
      for b in $DOUBLE_BASES; do plain 405 "$TEACHER" "$b" doubling; plain "$tag" "${CK[$tag]}" "$b" doubling; done
      # shellcheck disable=SC2086
      A=$(arms_over "$tag" "${CK[$tag]}" "lard$tag" $BASES $DOUBLE_BASES) \
        && B=$(arms_over 405 "$TEACHER" lard405 $BASES $DOUBLE_BASES) \
        || { log "double: its arms are not done"; bad=1; continue; }
      $PY scripts/lookahead_reads.py paired --a "$A" --b "$B" --bases "$(commas $BASES $DOUBLE_BASES)" --line doubled \
        --title "$tag minus iter-405, doubled" --out "$D/doubled.paired.json" | tee -a "$D/queue.log" \
        || { log "the doubled pairing did not read"; bad=1; continue; }
      decide_now || bad=1 ;;
    *) log "unknown stage $s"; exit 2 ;;
  esac
done
[[ $bad -eq 0 ]] || { log "a report did not read; the reads are on disk, relaunch for the reports"; exit 4; }
log "reads done ($STAGES)"
