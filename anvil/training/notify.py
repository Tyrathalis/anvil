"""Best-effort push for unattended runs.

One module so every long-running entry point (the selfplay driver, the
reads) can report its own end. A run that cannot announce its own
completion is a run someone has to babysit.
"""

from __future__ import annotations

import os
import shutil
import subprocess


def notify(title: str, msg: str, tag: str = "anvil") -> None:
    """Try $ANVIL_NOTIFY_CMD (an executable, invoked with title and message as
    its two arguments — wire ntfy/kdeconnect/mail there), then notify-send as
    the at-desk fallback. Never raises: no notification path may kill the job
    it exists to report on."""
    print(f"[{tag}] NOTIFY: {title} — {msg}", flush=True)
    # ADR-0107: every end-of-run note also lands on the alert queue (the
    # check-in's source of truth); the sinks below stay best-effort side effects
    try:
        import json as _json
        import uuid as _uuid
        from datetime import datetime as _dt
        from datetime import timezone as _tz

        from anvil.runs import state_dir as _sd
        with open(_sd() / "alerts.jsonl", "a") as _f:
            _f.write(_json.dumps({"id": _uuid.uuid4().hex[:12],
                                  "ts": _dt.now(_tz.utc).astimezone().isoformat(timespec="seconds"),
                                  "run": tag, "kind": "note", "msg": f"{title} — {msg}", "dir": None,
                                  "acked": False}) + "\n")
    except Exception as e:  # noqa: BLE001
        print(f"[{tag}] alert queue write failed: {e}", flush=True)
    if os.environ.get("ANVIL_NOTIFY_SILENT"):
        return  # test seam: the printed line is the event a test reads, and no desktop alert pops
    cmds = []
    if os.environ.get("ANVIL_NOTIFY_CMD"):
        cmds.append([os.environ["ANVIL_NOTIFY_CMD"], title, msg])
    cmds.append(["notify-send", "--urgency=critical", "--app-name=anvil", title, msg])
    for cmd in cmds:
        if shutil.which(cmd[0]) is None:
            continue
        try:
            subprocess.run(
                cmd, timeout=30, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except Exception as e:  # noqa: BLE001
            print(f"[{tag}] notify via {cmd[0]} failed: {e}", flush=True)
