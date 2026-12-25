"""Check real frames against the v2 interface freeze: the command of `anvil.v2.check.frames`, which says what it holds.

    uv run python scripts/v2_frame_check.py data/runs/<run> [--games N] [--no-schema] [--self-test]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2.check.frames import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
