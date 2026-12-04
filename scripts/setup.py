#!/usr/bin/env python3
"""One-time local setup (stdlib only): create .env with random LOCAL credentials, state dirs.

No exchange credentials are requested or created. Paper trading needs none.
"""

from __future__ import annotations

import os
import re
import secrets
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRS = [
    "user_data/data", "user_data/state/paper", "user_data/state/live", "user_data/state/backtest",
    "user_data/logs/paper", "user_data/logs/live", "user_data/models", "user_data/backtest_results",
    "reports/runs",
]


def main() -> int:
    for d in DIRS:
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    env = ROOT / ".env"
    if env.exists():
        print(".env already exists - leaving it untouched")
    else:
        text = (ROOT / ".env.example").read_text()
        text = re.sub(r"change-me-generated-by-make-setup", lambda _: secrets.token_urlsafe(32), text)
        env.write_text(text)
        env.chmod(stat.S_IRUSR | stat.S_IWUSR)
        print("created .env with random local API credentials (file mode 600; values not printed)")
    if not (ROOT / "config.live.json").exists():
        print("live config not present (expected): live trading stays disabled")
    if os.name == "nt":
        print("Windows detected: use Docker Desktop (WSL2 backend) - see README")
    print("setup complete. Next: make data && make test")
    return 0


if __name__ == "__main__":
    sys.exit(main())
