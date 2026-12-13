# Sourced by the read scripts (bash): report steps that cannot fail in silence.
#
# A paired comparison has failed when scripts/paired_arms.py exits non-zero, prints no "A - B:" line, prints a t
# that is not finite (a difference with no variance), or when its output cannot be written to the file named.
# A score has failed when scripts/arms_report.py exits non-zero or prints no winrate.
#
#   pair_into FILE TITLE A B   append "## TITLE" and the comparison of arms A and B to FILE. A failure is printed
#                              at once and remembered. It always returns 0, so the caller goes on (under `set -e`
#                              too) and a read still to run is not lost to a report step; pairs_ok is the gate.
#   pair_failed TITLE          remember a failure found elsewhere, for the same gate.
#   pairs_ok                   non-zero, naming every remembered failure, if there is one. Call it last and exit on it.
#   paired_cell FILE A B       write the comparison to FILE and print its "A - B: ..." line; return 1 on a failure.
#   winrate_cell LABEL ARMS JSON ERR   write the arms' report to JSON, its stderr to ERR, and print
#                              "winrate X ± Y"; return 1 on a failure.
# PY names the interpreter (default `uv run python`).
PAIR_FAILED=()
PAIR_TEXT=""; PAIR_WHY=""

# _pair_run A B: the comparison's output in PAIR_TEXT and why it failed in PAIR_WHY (empty when it read)
_pair_run() {
  local rc=0
  PAIR_WHY=""
  PAIR_TEXT=$(${PY:-uv run python} scripts/paired_arms.py --a "$1" --b "$2" 2>&1) || rc=$?
  if [[ $rc -ne 0 ]]; then PAIR_WHY="exit status $rc"
  elif ! grep -q '^A - B: ' <<<"$PAIR_TEXT"; then PAIR_WHY="no result line"
  elif grep -Eq '^A - B: .*t=-?(inf|nan)' <<<"$PAIR_TEXT"; then PAIR_WHY="t is not finite"
  fi
}

pair_failed() { PAIR_FAILED+=("$1"); }

pair_into() {
  local out=$1 title=$2
  _pair_run "$3" "$4"
  { echo "## $title"; echo "$PAIR_TEXT"; } >> "$out" || PAIR_WHY="could not write $out${PAIR_WHY:+; $PAIR_WHY}"
  if [[ -n $PAIR_WHY ]]; then
    echo "FAILED pairing ($PAIR_WHY): $title; see $out" >&2
    pair_failed "$title"
  fi
  return 0
}

pairs_ok() {
  [[ ${#PAIR_FAILED[@]} -eq 0 ]] && return 0
  echo "FAILED: ${#PAIR_FAILED[@]} report step(s) did not read:" >&2
  printf '  %s\n' "${PAIR_FAILED[@]}" >&2
  return 1
}

paired_cell() {
  local out=$1
  _pair_run "$2" "$3"
  echo "$PAIR_TEXT" > "$out" || return 1
  [[ -z $PAIR_WHY ]] || return 1
  grep -o 'A - B: [^)]*)' <<<"$PAIR_TEXT" | head -1
}

winrate_cell() {
  local got cell rc=0
  got=$(${PY:-uv run python} scripts/arms_report.py --arm "$1=$2" --out "$3" 2>"$4") || rc=$?
  [[ $rc -eq 0 ]] || return 1
  cell=$(grep -o "winrate [0-9.]* ± [0-9.]*" <<<"$got" | head -1)
  [[ -n $cell ]] || return 1
  echo "$cell"
}
