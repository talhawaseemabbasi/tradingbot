#!/usr/bin/env python3
"""Docker healthcheck for Freqtrade bots: healthy only if the TradeMind heartbeat (written every bot loop into
<state>/risk_state.sqlite) is younger than TM_HEALTH_MAX_AGE seconds (default 600).

State dir: $TM_HEALTH_STATE (e.g. user_data/state/experiments/EXP_BO1H_v1). Read-only; exit 0 = healthy, 1 = unhealthy.
Docker marks the container unhealthy; the scheduler/`make daily` alert, and the optional host watchdog restarts it.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import UTC, datetime


def main() -> int:
    state = os.environ.get("TM_HEALTH_STATE")
    max_age = float(os.environ.get("TM_HEALTH_MAX_AGE", "600"))
    if not state:
        print("TM_HEALTH_STATE not set")
        return 1
    try:
        with sqlite3.connect(f"file:{state}/risk_state.sqlite?mode=ro", uri=True, timeout=5) as c:
            row = c.execute("SELECT value FROM kv WHERE key = 'heartbeat'").fetchone()
        ts = datetime.fromisoformat(json.loads(row[0])["ts"])
        age = (datetime.now(UTC) - (ts if ts.tzinfo else ts.replace(tzinfo=UTC))).total_seconds()
    except Exception as exc:  # noqa: BLE001
        print(f"unhealthy: heartbeat unreadable ({type(exc).__name__})")
        return 1
    print(f"heartbeat {age:.0f}s old")
    return 0 if age < max_age else 1


if __name__ == "__main__":
    sys.exit(main())
