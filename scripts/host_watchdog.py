#!/usr/bin/env python3
"""Host-side watchdog (macOS launchd / Linux systemd timer), every 5 minutes. Optional; installed by the owner.

The in-container scheduler cannot report a Docker outage (it is down too), and Docker restarts only containers that
EXIT - not ones that hang. This script runs on the host and:
  * alerts (Telegram, if configured in .env) when Docker is unreachable, and again when it recovers;
  * restarts a `tradebot` compose-project container that is unhealthy for 2 consecutive checks, or that exited
    although the operator did not stop it (max 3 restarts per container per 6 hours, then alert only);
  * never touches containers of other projects, never starts the live profile, never places orders.
An intentional `make stop` / `make emergency-stop` writes user_data/state/OPERATOR_STOPPED; while it exists the watchdog
only reports. `make paper` removes it.

  python3 scripts/host_watchdog.py            # one check (what launchd runs)
  python3 scripts/host_watchdog.py --dry-run  # report what it would do
Standard library only (runs with the system python3). State: user_data/state/host_watchdog.json.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "user_data" / "state" / "host_watchdog.json"
STOP_MARKER = ROOT / "user_data" / "state" / "OPERATOR_STOPPED"
UTC = timezone.utc  # noqa: UP017 - must run on the macOS system python3 (3.9), which has no datetime.UTC
PROJECT = "tradebot"
NEVER_RESTART = {"tradebot-live"}
MAX_RESTARTS, WINDOW = 3, timedelta(hours=6)


def docker() -> str:
    for c in (shutil.which("docker"), "/usr/local/bin/docker", "/opt/homebrew/bin/docker", "/usr/bin/docker"):
        if c and Path(c).exists():
            return c
    return "docker"


def run(*args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run([docker(), *args], capture_output=True, text=True, timeout=timeout)


def env_value(key: str) -> str | None:
    if os.environ.get(key):
        return os.environ[key]
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def alert(text: str, dry: bool) -> None:
    print(f"ALERT: {text}")
    token, chat = env_value("TRADEMIND_TELEGRAM_BOT_TOKEN"), env_value("TRADEMIND_TELEGRAM_CHAT_ID")
    if dry or not (token and chat):
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": f"[HOST WATCHDOG - operational alert, no trading] ACTION REQUIRED: {text}"}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=10)  # noqa: S310
    except Exception as exc:  # noqa: BLE001
        print(f"telegram send failed: {type(exc).__name__}")


def containers() -> list[dict[str, str]]:
    r = run("ps", "-a", "--filter", f"label=com.docker.compose.project={PROJECT}", "--format", "{{json .}}")
    out = []
    for line in r.stdout.splitlines():
        d = json.loads(line)
        out.append({"name": d["Names"], "state": d["State"], "status": d["Status"]})
    return out


def check(dry: bool = False, now: datetime | None = None) -> dict[str, object]:
    now = now or datetime.now(UTC)
    st = json.loads(STATE.read_text()) if STATE.exists() else {"docker_down_since": None, "unhealthy": {}, "restarts": {}}
    report: dict[str, object] = {"at": now.isoformat(timespec="seconds"), "actions": []}
    try:
        up = run("info", "--format", "{{.ServerVersion}}", timeout=30).returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        up = False
    if not up:
        if not st["docker_down_since"]:
            st["docker_down_since"] = now.isoformat(timespec="seconds")
            alert("Docker is not reachable - all TradeMind bots are offline. Start Docker Desktop / check the host.", dry)
        report["docker"] = "down"
    else:
        if st["docker_down_since"]:
            alert(f"Docker is reachable again (down since {st['docker_down_since']}). Bots restart automatically.", dry)
            st["docker_down_since"] = None
        report["docker"] = "up"
        operator_stop = STOP_MARKER.exists()
        report["operator_stopped"] = operator_stop
        for c in containers():
            name = c["name"]
            if name in NEVER_RESTART or "-run-" in name:  # live profile / one-off `compose run` containers
                continue
            unhealthy = "(unhealthy)" in c["status"]
            exited = c["state"] in ("exited", "dead")
            prev = st["unhealthy"].get(name, 0)
            st["unhealthy"][name] = prev + 1 if unhealthy else 0
            needs = (unhealthy and prev >= 1) or exited
            if not needs:
                continue
            if operator_stop:
                if not exited:
                    alert(f"{name} is unhealthy (operator stop marker present: not restarting).", dry)
                continue
            recent = [t for t in st["restarts"].get(name, []) if now - datetime.fromisoformat(t) < WINDOW]
            if len(recent) >= MAX_RESTARTS:
                alert(f"{name} still {'exited' if exited else 'unhealthy'} after {len(recent)} restarts in 6 h - manual check needed.", dry)
                continue
            if not dry:
                r = run("restart", name, timeout=180) if not exited else run("start", name, timeout=180)
                ok = r.returncode == 0
            else:
                ok = True
            recent.append(now.isoformat(timespec="seconds"))
            st["restarts"][name] = recent
            report["actions"].append(f"{'would restart' if dry else 'restarted'} {name} ({'exited' if exited else 'unhealthy'})")
            alert(f"{name} was {'exited' if exited else 'unhealthy'}; {'restart attempted' if ok else 'RESTART FAILED'}.", dry)
    if not dry:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, indent=2))
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print(json.dumps(check(a.dry_run), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
