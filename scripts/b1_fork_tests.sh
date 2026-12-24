#!/usr/bin/env bash
# Build 1 of M14: the fork's v2 tests (forge.ai.anvil.V2*Test, and the undo's: AnvilUndoTest and GameMementoTest), each class in a JVM and a home of its own, several at
# a time. The classes are compiled once. A class alone does not see what another left in the process, which the
# surefire run of them all in one JVM does (the fork's test classes are order-dependent there).
#
#   bash scripts/b1_fork_tests.sh <out dir> [Class...]
#
# It exits 0 when every class ran and none of its tests failed or was skipped.
set -u
OUT=${1:?usage: b1_fork_tests.sh <out dir> [Class...]}; shift
REPO=$(cd "$(dirname "$0")/.." && pwd); WT=$(cd "${WT:-$REPO/../forge-b1c}" && pwd)
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
export JAVA_HOME=${JAVA_HOME_17:-$HOME/.local/opt/temurin17} DISPLAY=${DISPLAY:-:0}
( cd "$WT" && ~/.local/opt/maven/bin/mvn -q -o -P windows-linux -pl forge-gui-desktop -am test-compile \
    dependency:build-classpath -Dmdep.outputFile="$OUT/classpath.txt" -Dmdep.includeScope=test ) > "$OUT/compile.log" 2>&1 \
  || { echo "the compile FAILED, see $OUT/compile.log"; exit 1; }
cd "$WT/forge-gui-desktop" || exit 1
CP=$PWD/target/test-classes:$WT/forge-game/target/test-classes:$PWD/target/classes:$(cat "$OUT/classpath.txt")
OPENS=$(sed -n '/<argLine>/,/<\/argLine>/p' "$WT/pom.xml" | grep -v argLine | tr -s ' \n' ' ')
[[ $# -gt 0 ]] || set -- $(cd target/test-classes/forge/ai/anvil && ls V2*Test.class | sed 's/\.class//') \
  AnvilUndoTest $(for d in target/test-classes/forge/view/V2 ../forge-game/target/test-classes/forge/game/undo/; do ls $d*Test.class; done | sed 's/\.class//; s|.*test-classes/||; s|/|.|g')
export OUT CP OPENS
one() {
  mkdir -p "$OUT/home-$1"
  timeout 600 "$JAVA_HOME/bin/java" $OPENS -Xmx3g -Duser.home="$OUT/home-$1" -cp "$CP" org.testng.TestNG \
    -d "$OUT/ng-$1" -testclass "$([[ $1 == *.* ]] && echo "$1" || echo "forge.ai.anvil.$1")" > "$OUT/$1.log" 2>&1
  echo "$1 rc=$? $(grep 'Total tests' "$OUT/$1.log")"
}
export -f one
printf '%s\n' "$@" | xargs -P "${JOBS:-8}" -I{} bash -c 'one {}' | sort > "$OUT/summary.txt"
grep -vE 'rc=0 Total tests run: [1-9][0-9]*, Passes: [0-9]+, Failures: 0, Skips: 0' "$OUT/summary.txt"
bad=$(grep -cvE 'rc=0 Total tests run: [1-9][0-9]*, Passes: [0-9]+, Failures: 0, Skips: 0' "$OUT/summary.txt")
echo "$# classes, $(sed -n 's/.*tests run: \([0-9]*\).*/\1/p' "$OUT/summary.txt" | awk '{n += $1} END {print n + 0}') tests; $bad classes did not pass"
[[ $bad -eq 0 && $(wc -l < "$OUT/summary.txt") -eq $# ]]
