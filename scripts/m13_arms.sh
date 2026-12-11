#!/usr/bin/env bash
# M13 Build 3 (ADR-0135): the arms. One self-play loop per arm, each from big-run/iter-405 on the pinned
# jar, each stopped by the loop's wall budget (--wall-hours; a pause does not spend it). The arms differ in the
# lines marked ARM below and in nothing else:
#   control   the recipe of record (scripts/recipe.sh RECIPE + the ADR-0119 rung-2 value recipe)
#   control2  the same flags as control, on the corrected trainer and server (the X mask, the loss weighting, the
#             two model corrections; ADR-0135, addendum 11-27) and the research fork pin. Its own name, seed and port.
#   nosearch  no search in generation: no acting by it, no labels from it, no search-row terms in the trainer
#   soft      the control plus the soft-target term on the searched, un-acted windows (rl.py --soft-frac);
#             its weight is pinned from the dose ladder before the arm launches (SOFT_FRAC, no default)
# Usage (the arm and its hours are ARGUMENTS: `anvil.runs relaunch` re-runs the recorded command without the
# launch's environment):
#   uv run python -m anvil.runs launch --name m13-control --dir data/runs/m13-control --resume-on-gone \
#     --launched-by '<ListAgents name> [<ref>]' --watch data/training/m13-control --watch 'data/runs/m13-control-*' \
#     --stall-min 180 -- bash scripts/m13_arms.sh control 84
#   A third argument sets the soft arm's SOFT_FRAC; a fourth its SOFT_TEMP.
# A recipe change from the 11-27 audit is a switch, off unless named: any argument of the form +name, in any
# position. Each is one arm against a control (M13 plan, "Before any arm from audit-arms"):
#   +abil      the trainer loads the ability table (--train-abilities); +abil=<lr> also gives cand_abil_proj
#              its own learning-rate group (--abil-lr)
#   +surf      online surface distillation at 0.05 of the policy loss; needs +abil
#   +optstate  AdamW's moments carry across accepted iterations (without it the loop passes --no-opt-state)
#   +detach    the allocation head's loss stops at the trunk (--alloc-stopgrad-trunk)
#   +penalty0  --penalty 0 in place of 0.02: a reward change, so a fresh replay store
#   e.g. bash scripts/m13_arms.sh control2 84 +optstate, with NAME in the launch command's env prefix.
# A smoke overrides by environment: NAME GAMES ITERS ARMS_EVERY ARMS_GAMES PORT SEED DAYZERO=0.
# DUMP_RECIPE=1 prints the loop's command, one argument a line, and runs nothing.
set -u
# The entropy floor is 0.05 for every arm on this tree (the user, 11-30): the X mask takes about a third out of
# the composite entropy that the first control's and search off's 0.08 was set on.
ENT_FLOOR=0.05
SWITCHES=(); POS=()
for a in "$@"; do if [[ "$a" == +* ]]; then SWITCHES+=("${a#+}"); else POS+=("$a"); fi; done
set -- "${POS[@]}"
REPO=${REPO:-/home/tyrathalis/Everything/Projects/Anvil}; cd "$REPO"
ARM=${1:?arm: control | control2 | nosearch | soft}; HOURS=${2:-84}   # 84 loop hours an arm (ADR-0135, third addendum)
SOFT_FRAC=${3:-${SOFT_FRAC:-}}; SOFT_TEMP=${4:-${SOFT_TEMP:-0.1}}
case "$ARM" in
  control)  SEED_DEFAULT=20261201; PORT_DEFAULT=50140 ;;
  control2) SEED_DEFAULT=20261204; PORT_DEFAULT=50152 ;;
  nosearch) SEED_DEFAULT=20261202; PORT_DEFAULT=50144 ;;
  soft)     SEED_DEFAULT=20261203; PORT_DEFAULT=50148
            [[ -n "$SOFT_FRAC" ]] || { echo "soft arm: SOFT_FRAC is pinned from the dose ladder; pass it as the third argument"; exit 2; } ;;
  *) echo "unknown arm $ARM"; exit 2 ;;
esac
NAME=${NAME:-m13-$ARM}; OUT=$REPO/data/runs/$NAME
DUMP=${DUMP_RECIPE:-}   # set: print the loop's command, one argument a line, and run nothing (scripts/recipe_dump.py)
[[ -n "$DUMP" ]] || mkdir -p "$OUT"
START=data/training/big-run/iter-405/train/last.pt
JAR=${JAR:-data/runs/fb-pair-proof-20261210/forge-fbpair-2d10c8b369.jar}   # the research fork pin (docs/data/state.yaml)
ABIL="--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3"            # the merged jar's ability table
BANK=data/runs/m12-build1; RUN_BANK=data/runs/run-holdout-seg4
SEED=${SEED:-$SEED_DEFAULT}; PORT=${PORT:-$PORT_DEFAULT}
GAMES=${GAMES:-480}; ITERS=${ITERS:-5000}; ARMS_EVERY=${ARMS_EVERY:-5}; ARMS_GAMES=${ARMS_GAMES:-200}
RL_WORKERS=${RL_WORKERS:-12}
. "$REPO/scripts/recipe.sh"
export ANVIL_EXTRA_JVM_OPTS="-Danvil.crash.trace=true -XX:+UseParallelGC"
log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }

# ARM: the search half. The control and the soft arm generate under RECIPE; nosearch passes no recipe, so the
# loop runs its pre-wiring path (no -search on the workers, no --search in the trainer, no with-lookahead arm).
case "$ARM" in
  control|control2)
            ARM_FLAGS=(--search-recipe "$RECIPE" --search-alloc head --search-floor 0.1 --arms-lookahead on) ;;
  nosearch) ARM_FLAGS=(); VETO_MULT=2.5 ;;   # ADR-0135 addendum 1: fewer vetoes per iteration without search, so a wider line
  soft)     ARM_FLAGS=(--search-recipe "$RECIPE" --search-alloc head --search-floor 0.1 --arms-lookahead on
                       --soft-frac "$SOFT_FRAC" --soft-temp "$SOFT_TEMP" --soft-carry-w) ;;
esac

PENALTY=0.02; OPT_STATE=(--no-opt-state); CHANGE_FLAGS=(); HAS_ABIL=0; HAS_SURF=0
for sw in "${SWITCHES[@]}"; do
  case "$sw" in
    abil)      CHANGE_FLAGS+=(--train-abilities); HAS_ABIL=1 ;;
    abil=*)    CHANGE_FLAGS+=(--train-abilities --abil-lr "${sw#abil=}"); HAS_ABIL=1 ;;
    surf)      CHANGE_FLAGS+=(--surf-distill-frac 0.05 --surf-distill-carry-w); HAS_SURF=1 ;;
    optstate)  OPT_STATE=() ;;
    detach)    CHANGE_FLAGS+=(--alloc-stopgrad-trunk) ;;
    penalty0)  PENALTY=0 ;;
    *) echo "unknown switch +$sw"; exit 2 ;;
  esac
done
[[ $HAS_SURF == 1 && $HAS_ABIL == 0 ]] && { echo "+surf needs +abil: the surface heads are served with the ability table"; exit 2; }
[[ $HAS_SURF == 1 && "$ARM" == nosearch ]] && { echo "+surf needs a searched arm"; exit 2; }

# Day zero on the in-loop instrument (a control only, once): iter-405 on the in-loop arm's seeds and pairs,
# network alone. The plan's "control falls" kill condition compares the mid-point in-loop read with it.
if [[ -z "$DUMP" && "$ARM" == control* && "${DAYZERO:-1}" == 1 && ! -f "$OUT/dayzero.done" ]]; then
  log "day zero: iter-405 on the in-loop arm's seeds ($ARMS_GAMES per seat)"
  nice -n 39 uv run python scripts/final_read.py --ckpt "$START" --name "$NAME-dayzero" --games "$ARMS_GAMES" \
    --seed-base 20260710 --workers 24 --port $((PORT + 2)) --servers 0 --jar "$JAR" --server-args "$ABIL" \
    --skip-ante --quiet >> "$OUT/dayzero.log" 2>&1 && touch "$OUT/dayzero.done" || log "day zero FAILED (the loop goes on; rerun by hand)"
fi

T_LOOP=$(date +%s)
while true; do
  CMD=(uv run python -m anvil.training.selfplay --name "$NAME" --ckpt "$START" --iterations "$ITERS" --wall-hours "$HOURS" \
    --games "$GAMES" --games-per-pair 2 --workers 24 --chunk 30 --port "$PORT" --seed-base "$SEED" \
    --temperature 1.0 --replay 4 --fresh-weight 1.0 --replay-weight 0.33 --rl-workers "$RL_WORKERS" --epochs 1 --lr 1e-5 \
    --ent-weight 0.003 --ent-floor "$ENT_FLOOR" --rl-seg 128 --guard-kl 0.06 --guard-ent-mult 2.0 --guard-veto-mult "${VETO_MULT:-1.5}" \
    --guard-casts-floor 0.8 --guard-alloc-share 0.10 --penalty "$PENALTY" --heur-frac 0.5 --mc-frac 0.1 --value-weight 0.5 --traj-per-step 4 \
    --arms-every "$ARMS_EVERY" --arms-pairs data/runs/d5arm-d0-s0-20260714-143546/pairs.txt --arms-games "$ARMS_GAMES" --arms-seed-base 20260710 \
    --reask --jar "$JAR" --server-args "$ABIL" "${ARM_FLAGS[@]}" "${CHANGE_FLAGS[@]}" "${OPT_STATE[@]}" \
    --distill-carry-w --alloc-carry-w --state-bank "$BANK" --guard-spearman-floor "${SPEARMAN_FLOOR:-0.30}" \
    --state-bank-run "$RUN_BANK" --guard-spearman-run-floor 0 \
    --value-anchor "$BANK" --anchor-weight 0.1 --anchor-every 32 --guard-anchor-gap 0.15 \
    --value-stopgrad-trunk --trunk-lr 3e-6 --value-head-lr 1e-4 \
    --grad-norm-every 50 --train-mem-floor-gb "${MEM_FLOOR:-24}")
  if [[ -n "$DUMP" ]]; then printf 'ANVIL_EXTRA_JVM_OPTS=%s\n' "$ANVIL_EXTRA_JVM_OPTS"; printf '%s\n' "${CMD[@]}"; exit 0; fi
  log "arm $ARM: loop $NAME switches='${SWITCHES[*]}' wall_hours=$HOURS rl_workers=$RL_WORKERS seed_base=$SEED port=$PORT"
  "${CMD[@]}" >> "$OUT/loop.log" 2>&1
  rc=$?
  if [[ $rc -eq 75 ]]; then log "another loop holds data/training/$NAME/loop.lock; this copy exits and touched nothing"; exit 1; fi
  # the memory watchdog's retry (the big run's rule): a learner it terminated fails the loop; rerun with half the workers
  if [[ $rc -ne 0 && -f "$OUT/WATCHDOG-TRIP" && $(stat -c %Y "$OUT/WATCHDOG-TRIP") -ge $T_LOOP && $RL_WORKERS -gt 2 ]]; then
    RL_WORKERS=$((RL_WORKERS / 2)); log "the memory watchdog tripped; rerunning with --rl-workers $RL_WORKERS"; continue
  fi
  break
done
log "arm $ARM: loop exit rc=$rc"
exit $rc
