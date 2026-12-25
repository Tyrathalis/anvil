"""The bar's lines 18 to 21 and the writer behind them, read from real frames: the command of `anvil.v2.check.bar`,
which says what each line holds.

    uv run python scripts/v2_bar_check.py <run> [<run> ...] [--games N] [--jobs N] [--only answers,facts] [--self-test]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2.check.bar import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
