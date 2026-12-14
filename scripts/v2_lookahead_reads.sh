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
# The doses are the fit's (scripts/lookahead_reads.py doses on FIT, scripts/lookahead_fit_grid.py's --out), in the
# plan's tie order (T05, then T025), and must be the very doses the shakedown read (its doses.json). A dose the
# fit's selection dropped is named dropped, with the selection's reason. A dose its shakedown stopped
# (SHAKE_DIR/<tag>.verdict reads stopped) is not read: the lines name it as stopped, with the stops it met, which is
# not a measured loss. A dose whose shakedown is not bound to its selected checkpoint, or whose verdict is no-read
# or missing, is refused. Line 3 is read on the doses that were read, an interpretation of "both doses" that awaits
# the user's confirmation (the arm file). The lines write lines.json and final.json, the decision the precon stage
# reads, both bound to the doses, the paired files and the arms' completion records; the head to head adds line 5
# to final.json (a pass whose head to head is due waits for it), and line 4's one doubling (STAGES=double, DOUBLE
# the lines' better dose, after an unclear verdict, checked before it plays) replaces its decision. A decision
# that does not recompute is removed, never left standing. Each read is checked against its own manifest
# (scripts/lookahead_reads.py verify) before it is marked done, and every pairing takes its arms through their
# completion records.
# Exit codes are scripts/v2_lookahead_lib.sh's: 0 done, 1 a failure, 3 stopped (a STOP between stages or reaching a
# read; a pause only when `anvil.runs pause` wrote it), 4 a report that did not read. The same command resumes.
# Launch:
#   uv run python -m anvil.runs launch --name la-reads --dir data/runs/lookahead-pilot/reads --quiet-box \
#     --launched-by '<ListAgents name> [<ref>]' --watch 'data/runs/lard*' --watch 'data/runs/la-h2h*' \
#     --stall-min 120 --resume-on-gone \
#     -- bash scripts/v2_lookahead_reads.sh
#   the doubling: ... -- env DOUBLE=T05 STAGES="double precon" bash scripts/v2_lookahead_reads.sh
#   env: FIT (the fit grid's directory), SHAKE_DIR, STAGES ("ref dose lines h2h precon"), DOUBLE, WORKERS, PORT,
#   JAR.
set -u -o pipefail
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
FIT=${FIT:-$REPO/data/runs/lookahead-pilot/fit}
D=${OUT_DIR:-$REPO/data/runs/lookahead-pilot/reads}; mkdir -p "$D"
SHAKE_DIR=${SHAKE_DIR:-$REPO/data/runs/lookahead-pilot/shakedown}
STAGES=${STAGES:-"ref dose lines h2h precon"}
BASES="20270511 20270512"; H2H_BASE=20270513; DOUBLE_BASES="20270514 20270515"; PC_BASE=20270516
GAMES=${GAMES:-2500}; GPP=${GPP:-5}; WORKERS=${WORKERS:-24}; PORT=${PORT:-50336}; H2H_PORT=${H2H_PORT:-50340}
H2H_GAMES=${H2H_GAMES:-5000}; PC_GAMES=${PC_GAMES:-1000}; PC_GPP=${PC_GPP:-2}; SERVERS=0
PAIRS=data/runs/d5arm-d0-s0-20260714-143546/pairs.txt
JAR=${JAR:-$REPO/data/runs/optid-proof-20261213/forge-optid-a56adb3c27.jar}
JAR_SHA=${JAR_SHA:-cb9b6c55555a6a32988c6e31ed91ae6b850db5c4f434f7f3c81904f5b4693277}
TEACHER=${TEACHER:-data/training/big-run/iter-405/train/last.pt}
ABIL=data/embeddings/abil-cf2ca6ba-m13-qwen3
PC=data/runs/m13-precon; PC_VERSION=precon-620a4be5; PC_ABIL=data/embeddings/abil-precon-m13-qwen3
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true"
QUIET_FLAG=(); [[ -n ${QUIET:-} ]] && QUIET_FLAG=(--quiet)
PY=${PY:-"uv run python"}
PRODUCTION=1
# shellcheck source=scripts/v2_lookahead_lib.sh
source "$REPO/scripts/v2_lookahead_lib.sh"
preflight
jget() { $PY -c 'import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2]); print("" if v is None else v)' "$1" "$2"; }

$PY scripts/lookahead_reads.py decks --pairs "$PAIRS" >> "$D/queue.log" 2>&1 \
  || { log "the decks are not installed as the pool built them (see $D/queue.log)"; exit 1; }

# ---- the doses: the fit's, as the shakedown read them; read (go), stopped (stopped), dropped (the selection) ----
DOSE_LINES=$($PY scripts/lookahead_reads.py doses --fit "$FIT" --out "$D/doses.json" 2>>"$D/queue.log") \
  || { log "the fit's selections under $FIT do not read (see $D/queue.log)"; exit 1; }
$PY -c 'import json,sys; a,b=(json.load(open(f))["doses"] for f in sys.argv[1:]); sys.exit(a!=b)' \
  "$D/doses.json" "$SHAKE_DIR/doses.json" 2>>"$D/queue.log" \
  || { log "the fit's doses are not the ones the shakedown in $SHAKE_DIR read"; exit 1; }
declare -A CK=() DROP=()
ORDER=(); READ=()
while read -r kind tag rest <&3; do
  ORDER+=("$tag")
  if [[ $kind == dropped ]]; then DROP[$tag]=$rest; log "$tag: dropped at the fit's selection ($rest)"; continue; fi
  ckpt=$rest
  [[ $kind == read && -f $ckpt ]] || { log "the fit's doses do not read: $kind $tag $rest"; exit 1; }
  # its shakedown: the arms of this checkpoint, the verdict of those arms
  done_for "$SHAKE_DIR/$tag" "$ckpt" "lash$tag" plain "$SHAKE_DIR/$tag.manifest.json" \
    || { log "$tag: no shakedown of $ckpt is done in $SHAKE_DIR"; exit 1; }
  $PY -c 'import json,sys; j=json.load(open(sys.argv[1]))["identity"]; sys.exit(j.get("ckpt_sha256")!=sys.argv[2] or ",".join(j["dose"])!=sys.argv[3])' \
    "$SHAKE_DIR/$tag.json" "$(sha_of "$ckpt")" "$(cat "$SHAKE_DIR/$tag.done")" 2>>"$D/queue.log" \
    || { log "$tag: the shakedown's verdict in $SHAKE_DIR is not of $ckpt's arms"; exit 1; }
  CK[$tag]=$ckpt
  v=$(cat "$SHAKE_DIR/$tag.verdict" 2>/dev/null || echo none)
  case $v in
    go) READ+=("$tag") ;;
    stopped)
      why=$($PY -c 'import json,sys; print(",".join(json.load(open(sys.argv[1]))["reasons"]))' "$SHAKE_DIR/$tag.json") \
        || { log "$tag: its shakedown reads stopped and names no stops"; exit 1; }
      log "$tag: stopped at its shakedown ($why): not read, which is not a measured loss" ;;
    *) log "$tag: its shakedown reads '$v' ($SHAKE_DIR/$tag.verdict): no strength read without a go or a stop"; exit 1 ;;
  esac
done 3<<< "$DOSE_LINES"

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
write_final() {  # the decision the precon stage reads: the lines', with the doubling and line 5 where they ran
  local args=(--lines "$D/lines.json" --doses "$D/doses.json" --bindings "$D")
  if [[ -f "$D/doubled.tag" && -f "$D/doubled.paired.json" ]]; then
    args+=(--doubled "$D/doubled.paired.json" --doubled-dose "$(cat "$D/doubled.tag")")
  fi
  [[ -f "$D/h2h.json" ]] && args+=(--h2h "$D/h2h.json")
  $PY scripts/lookahead_reads.py final "${args[@]}" --out "$D/final.json" | tee -a "$D/queue.log" \
    || { log "final: the decision did not read"; rm -f "$D/final.json"; return 1; }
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
      rm -f "$D/lines.json" "$D/final.json"; specs=(); lbad=0
      for tag in "${ORDER[@]}"; do
        if [[ -n ${DROP[$tag]+x} ]]; then specs+=(--dose "$tag=dropped:${DROP[$tag]}"); continue; fi
        if [[ " ${READ[*]} " != *" $tag "* ]]; then
          specs+=(--dose "$tag=stopped:$($PY -c 'import json,sys; print(", ".join(json.load(open(sys.argv[1]))["reasons"]))' "$SHAKE_DIR/$tag.json")")
          continue
        fi
        # shellcheck disable=SC2086
        A=$(arms_over "$tag" "${CK[$tag]}" "lard$tag" $BASES) && B=$(arms_over 405 "$TEACHER" lard405 $BASES) \
          || { log "pairing $tag: its arms are not done"; lbad=1; continue; }
        $PY scripts/lookahead_reads.py paired --a "$A" --b "$B" \
          --bases "$(commas $BASES)" --line dose --title "$tag minus iter-405" --out "$D/$tag.paired.json" \
          > "$D/$tag.paired.txt" 2>&1 || { log "pairing $tag did not read (see $D/$tag.paired.txt)"; lbad=1; continue; }
        tee -a "$D/queue.log" < "$D/$tag.paired.txt"
        specs+=(--dose "$tag=$D/$tag.paired.json")
      done
      if [[ $lbad -ne 0 ]]; then log "lines: a pairing did not read; no lines"; bad=1; continue; fi
      $PY scripts/lookahead_reads.py lines "${specs[@]}" --doses "$D/doses.json" --bindings "$D" --out "$D/lines.json" \
        | tee -a "$D/queue.log" \
        || { log "lines did not read"; rm -f "$D/lines.json"; bad=1; continue; }
      write_final || bad=1 ;;
    h2h)
      rm -f "$D/h2h.json" || { log "h2h: the old line 5 cannot be removed"; exit 1; }
      [[ -f "$D/lines.json" ]] || { log "h2h: no lines.json"; bad=1; continue; }
      $PY scripts/lookahead_reads.py lines-check --lines "$D/lines.json" --doses "$D/doses.json" >> "$D/queue.log" 2>&1 \
        || { log "h2h: the lines no longer stand on their evidence; read the lines again"; rm -f "$D/final.json"; bad=1; continue; }
      if [[ $(jget "$D/lines.json" h2h) != True ]]; then log "h2h: the better dose reads under +0.3pp; not run"; continue; fi
      better=$(jget "$D/lines.json" better); ck=${CK[$better]}
      name=la-h2h-$(sha_of "$ck" | cut -c1-8)   # its own resume is keyed by name: one name a checkpoint
      report=data/runs/$name-h2h.json
      log "h2h: $better ($ck) against iter-405, seed base $H2H_BASE, as $name"
      rc=0
      # h2h_read.py resumes at the game, merges a finished arm, scores complete arms without a server, and exits 3
      # on a stop with games to play; its report is written atomically with its identity
      $PY scripts/h2h_read.py --a "$ck" --b "$TEACHER" --name "$name" --games "$H2H_GAMES" --games-per-pair "$GPP" \
        --seed-base "$H2H_BASE" --workers "$WORKERS" --port "$H2H_PORT" --jar "$JAR" --pairs-file "$PAIRS" \
        "--server-args=--abilities $ABIL --no-carry" --pause-exit 3 >> "$D/h2h.log" 2>&1 || rc=$?
      [[ $rc -eq 3 ]] && { log "h2h stopped with games to play (exit 3); the same command resumes"; exit 3; }
      [[ $rc -eq 0 ]] || { log "h2h FAILED (rc $rc; see $D/h2h.log)"; exit 1; }
      $PY scripts/lookahead_reads.py h2h --report "$report" --dose "$better" --a "$ck" --b "$TEACHER" \
        --seed-base "$H2H_BASE" --games "$H2H_GAMES" --pairs "$PAIRS" --jar-sha "$JAR_SHA" --out "$D/h2h.json" \
        | tee -a "$D/queue.log" \
        || { log "line 5 did not read"; rm -f "$D/h2h.json" "$D/final.json"; bad=1; continue; }
      cp "$report" "$D/h2h-report.json.tmp" && mv "$D/h2h-report.json.tmp" "$D/h2h-report.json" \
        || { log "h2h: the report could not be copied"; exit 1; }
      write_final || bad=1 ;;
    precon)
      [[ -f "$D/final.json" ]] || { log "precon: no final.json"; bad=1; continue; }
      # the decision stands on the lines it was bound to, recomputed now
      write_final || { bad=1; continue; }
      if [[ $(jget "$D/final.json" precon) != True ]]; then log "precon: the decision is not a pass; not run"; continue; fi
      better=$(jget "$D/final.json" dose)
      for pair in "405=$TEACHER" "$better=${CK[$better]}"; do
        tag=${pair%%=*}; ckpt=${pair#*=}; out=$D/precon-$tag; pck=$out/ckpt-$PC_VERSION-idnull.pt
        src=$(sha_of "$ckpt") || { log "precon: $ckpt cannot be read"; exit 1; }
        if [[ -f $pck ]]; then
          # an extended table is reused only when it was made from this checkpoint
          [[ $(cat "$out/source.sha256" 2>/dev/null) == "$src" ]] \
            || { log "precon: $pck was not made from $ckpt; move $out aside"; exit 1; }
        else
          mkdir -p "$out"
          $PY scripts/m13_precon_table.py --ckpt "$ckpt" --names "$PC/precon-names.txt" --tag precon --out-dir "$out" \
            >> "$out/table.log" 2>&1 || { log "precon table of $tag FAILED"; exit 1; }
          [[ -f $pck ]] || { log "precon table wrote no $pck"; exit 1; }
          echo "$src" > "$out/source.sha256.tmp" && mv "$out/source.sha256.tmp" "$out/source.sha256" \
            || { log "precon: the table's source could not be recorded"; exit 1; }
        fi
        key=$D/pc$tag-$PC_BASE
        write_manifest "$key.manifest.json" precon dose "$PC/pairs.txt" "$PC_BASE" "$PC_GAMES" "$PC_GPP" "$pck" "$PC_ABIL" "" \
          "--abilities $PC_ABIL --no-carry"
        run_read "$key" "lardpc$tag-${PC_BASE: -2}" "$PC_BASE" "$pck" "$key.manifest.json" 0 --games "$PC_GAMES" \
          --games-per-pair "$PC_GPP" --workers "$WORKERS" --port "$PORT" --servers 0 --pairs-file "$PC/pairs.txt" \
          --pool-version "$PC_VERSION" "--server-args=--abilities $PC_ABIL --no-carry"
      done
      A=$(arms_over "pc$better" "$D/precon-$better/ckpt-$PC_VERSION-idnull.pt" "lardpc$better" "$PC_BASE") \
        && B=$(arms_over pc405 "$D/precon-405/ckpt-$PC_VERSION-idnull.pt" lardpc405 "$PC_BASE") \
        || { log "precon: its arms are not done"; bad=1; continue; }
      $PY scripts/lookahead_reads.py paired --a "$A" --b "$B" \
        --bases "$PC_BASE" --title "$better minus iter-405 on held-out precons" --out "$D/precon.paired.json" \
        | tee -a "$D/queue.log" || { log "the precon pairing did not read"; bad=1; } ;;
    double)
      tag=${DOUBLE:?DOUBLE names the better dose}
      [[ -f "$D/lines.json" ]] || { log "double: no lines.json"; exit 1; }
      [[ $(jget "$D/lines.json" verdict) == unclear ]] || { log "double: the lines read $(jget "$D/lines.json" verdict), not unclear"; exit 1; }
      [[ $(jget "$D/lines.json" better) == "$tag" ]] || { log "double: $tag is not the lines' better dose $(jget "$D/lines.json" better)"; exit 1; }
      if [[ -f "$D/doubled.tag" && $(cat "$D/doubled.tag") != "$tag" ]]; then
        log "double: $(cat "$D/doubled.tag") was doubled already; there is no second doubling"; exit 1
      fi
      # before any doubling game: the lines still stand on their evidence, and the original arms are done for the
      # dose's selected checkpoint and the teacher's
      $PY scripts/lookahead_reads.py lines-check --lines "$D/lines.json" --doses "$D/doses.json" >> "$D/queue.log" 2>&1 \
        || { log "double: the lines no longer stand on their evidence"; exit 1; }
      # shellcheck disable=SC2086
      { arms_over "$tag" "${CK[$tag]}" "lard$tag" $BASES && arms_over 405 "$TEACHER" lard405 $BASES; } > /dev/null
      echo "$tag" > "$D/doubled.tag.tmp" && mv "$D/doubled.tag.tmp" "$D/doubled.tag" || { log "doubled.tag"; exit 1; }
      rm -f "$D/doubled.paired.json" || exit 1
      for b in $DOUBLE_BASES; do plain 405 "$TEACHER" "$b" doubling; plain "$tag" "${CK[$tag]}" "$b" doubling; done
      # shellcheck disable=SC2086
      A=$(arms_over "$tag" "${CK[$tag]}" "lard$tag" $BASES $DOUBLE_BASES) \
        && B=$(arms_over 405 "$TEACHER" lard405 $BASES $DOUBLE_BASES) \
        || { log "double: its arms are not done"; bad=1; continue; }
      $PY scripts/lookahead_reads.py paired --a "$A" --b "$B" --bases "$(commas $BASES $DOUBLE_BASES)" --line doubled \
        --title "$tag minus iter-405, doubled" --out "$D/doubled.paired.json" | tee -a "$D/queue.log" \
        || { log "the doubled pairing did not read"; bad=1; continue; }
      write_final || bad=1 ;;
    *) log "unknown stage $s"; exit 2 ;;
  esac
done
[[ $bad -eq 0 ]] || { log "a report did not read; the reads are on disk, relaunch for the reports"; exit 4; }
log "reads done ($STAGES)"
