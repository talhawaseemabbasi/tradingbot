"""Persistent manual kill switch.

The switch is a JSON file in the mode-specific state directory. Its *presence* blocks all new
entries (fail-closed: an unreadable/corrupt file still counts as ENGAGED). Exits and protective
stops keep being managed by Freqtrade. Disengaging requires an explicit operator action.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FILENAME = "KILL_SWITCH.json"


def killswitch_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / FILENAME


def is_engaged(state_dir: str | Path) -> bool:
    return killswitch_path(state_dir).exists()


def read(state_dir: str | Path) -> dict[str, Any] | None:
    p = killswitch_path(state_dir)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except Exception:  # corrupt file still means engaged
        return {"engaged": True, "reason": "unreadable kill switch file (treated as engaged)"}


def engage(state_dir: str | Path, reason: str, operator: str = "operator") -> dict[str, Any]:
    p = killswitch_path(state_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "engaged": True,
        "reason": reason,
        "operator": operator,
        "engaged_at": datetime.now(UTC).isoformat(),
    }
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2))
    os.replace(tmp, p)  # atomic on POSIX and Windows
    return payload


def disengage(state_dir: str | Path) -> bool:
    p = killswitch_path(state_dir)
    if not p.exists():
        return False
    p.unlink()
    return True
