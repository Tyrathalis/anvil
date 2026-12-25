# What the b1 proof chains share; sourced, never run. Bash reads a script as it runs: change no file a live chain uses.
#
# The caller sets REPO, WT (the fork's worktree), JAR and OUT (an existing directory) first, and PORT before `serve`.

export DISPLAY=${DISPLAY:-:0}
export XAUTHORITY=${XAUTHORITY:-$(ls /run/user/1000/xauth_* 2>/dev/null | head -1)}

log() { echo "$(date -Iseconds) $*" | tee -a "$OUT/queue.log"; }

jar_of_worktree() { # [dry|exact]: exits unless the jar is of the worktree's commit, clean, or its resources are the same tree
  local want head
  [[ -f "$JAR" ]] || { log "no jar at $JAR"; exit 2; }
  if [[ ! -f "${JAR%.jar}.commit" ]]; then
    [[ "${1:-}" == dry ]] || { log "the jar $JAR names no commit"; exit 2; }
    export ANVIL_ALLOW_JAR_MISMATCH=1
    log "DRY RUN: the jar $JAR names no commit, so this is no proof of a commit"
    return 0
  fi
  want=$(cat "${JAR%.jar}.commit"); head=$(git -C "$WT" rev-parse HEAD)
  [[ -z "$(git -C "$WT" status --porcelain)" ]] || { log "the worktree $WT is not clean"; exit 2; }
  [[ "$want" == "$head" ]] && return 0
  [[ "${1:-}" != exact ]] && git -C "$WT" diff --quiet "$want" "$head" -- forge-gui/res \
    || { log "the worktree is at $head, the jar is $want, and forge-gui/res differs or an exact match is asked"; exit 2; }
  export ANVIL_ALLOW_JAR_MISMATCH=1
  log "the worktree is at $head and the jar is $want; forge-gui/res is the same tree at both"
}

newest_run() { ls -dt "$REPO"/data/runs/"$1"-2* 2>/dev/null | head -1; } # the last run of a purpose

on_disk() { # a purpose and its games: 0 where this jar's whole run of them is on disk, 1 where none is, 2 where another is
  local run; run=$(newest_run "$1")
  [[ -n "$run" ]] || return 1
  uv run python - "$run" "$2" "$(sha256sum "$JAR" | cut -d' ' -f1)" <<'P' || { log "the run $run is not this read's: move it away"; return 2; }
import json, pathlib, sys
run, games, jar = pathlib.Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
said = json.loads((run / "run.json").read_text())
wrong = [f"{k} is {got}, not {want}" for k, got, want in
         (("games", said["games"], games), ("jar_sha256", said["jar_sha256"], jar),
          ("summary.json", (run / "summary.json").exists(), True)) if got != want]
print("\n".join(wrong))
sys.exit(bool(wrong))
P
  log "$1 is on disk at $run"
}

SERVER_PID_FILE=$OUT/server.pid
serve() { # name, the counters' file, then the server's arguments: starts a server on PORT and waits until it serves
  local name=$1 counters=$2 started pid; shift 2
  if [[ -n "$(ss -ltnH "sport = :$PORT")" ]]; then log "port $PORT is held by another program; $name is not served"; return 1; fi
  : > "$OUT/$name.ready"
  uv run python scripts/v2_serve.py --port "$PORT" --counters "$counters" "$@" \
    > >(tee -a "$OUT/$name.server.log" >> "$OUT/$name.ready") 2>&1 &
  started=$!
  for _ in $(seq 1 120); do
    if grep -q "^v2 server on" "$OUT/$name.ready"; then
      pid=$(ss -ltnpH "sport = :$PORT" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -1)
      [[ -n "$pid" ]] && { echo "$pid" > "$SERVER_PID_FILE"; return 0; }
    fi
    kill -0 "$started" 2>/dev/null || break
    sleep 1
  done
  log "the server of $name did not serve"; tail -n 5 "$OUT/$name.server.log" | tee -a "$OUT/queue.log"
  kill -TERM "$started" 2>/dev/null
  return 1
}
unserve() { # stops the server `serve` started, and waits until it is gone
  local pid; pid=$(cat "$SERVER_PID_FILE" 2>/dev/null)
  [[ -n "$pid" ]] || return 0
  kill -TERM "$pid" 2>/dev/null
  for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  : > "$SERVER_PID_FILE"
}
