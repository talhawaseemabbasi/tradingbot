#!/usr/bin/env python3
"""make backup / make restore helper: backup_cli.py backup <mode> | restore <mode> <snapshot_dir>."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from trademind.backup import backup, restore  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in ("backup", "restore") or sys.argv[2] not in ("paper", "live", "ai_shadow"):
        print(__doc__)
        return 2
    if sys.argv[1] == "backup":
        print(f"snapshot: {backup(ROOT, sys.argv[2])}")
        return 0
    if len(sys.argv) < 4:
        print("restore needs a snapshot directory")
        return 2
    files = restore(ROOT, sys.argv[2], ROOT / sys.argv[3])
    print(f"restored {files}; the previous state was moved aside. Start the bot: it reconciles before any entry.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
