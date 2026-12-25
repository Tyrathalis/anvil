#!/usr/bin/env bash
# Build 1 of M14 (m14-plan.md): build the fork worktree's jar and keep it beside its commit.
#   bash scripts/b1_build.sh <tag>      -> data/runs/m14-b1/forge-b1-<tag>.jar and .commit
# The worktree must be clean: the .commit file is the jar's identity until the jar names its own (O-101).
# It builds from clean: b1_fork_tests.sh compiles the same tree with Java 17, and Maven would put those classes in the jar.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd); TAG=${1:?tag}
WT=${WT:-$REPO/../forge-b1c}; OUT=$REPO/data/runs/m14-b1; mkdir -p "$OUT"
[[ -z "$(git -C "$WT" status --porcelain)" ]] || { echo "the worktree $WT is not clean" >&2; exit 2; }
( cd "$WT" && ~/.local/opt/maven/bin/mvn -q -o -P windows-linux -pl forge-gui-desktop -am clean package -DskipTests ) \
  > "$OUT/build-$TAG.log" 2>&1 || { echo "build FAILED, see $OUT/build-$TAG.log" >&2; exit 1; }
JAR=$(ls -t "$WT"/forge-gui-desktop/target/forge-gui-desktop-*-jar-with-dependencies.jar | head -1)
cp "$JAR" "$OUT/forge-b1-$TAG.jar"
git -C "$WT" rev-parse HEAD > "$OUT/forge-b1-$TAG.commit"
echo "$OUT/forge-b1-$TAG.jar $(cat "$OUT/forge-b1-$TAG.commit")"
