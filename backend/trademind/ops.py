"""Operational reliability helpers used by the scheduler and `make daily` (read-only unless stated).

* outage detection from the scheduler's own heartbeat gap (host asleep, Docker stopped, crash) -> OUTAGES.md
* SQLite integrity checks (PRAGMA quick_check) of every state DB
* backup verification (integrity_check of every snapshot + manifest completeness) and a restore test into a
  throw-away directory (never into the live state directory)
* data freshness / disk space checks

Nothing here places orders, changes risk limits or edits strategy registries.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

OUTAGE_MIN = timedelta(minutes=10)
OUTAGES_MD = Path("reports/ops/OUTAGES.md")
OUTAGES_JSON = Path("reports/ops/outages.json")
RESTORE_TEST = Path("reports/ops/restore_test.json")


def state_dirs(root: Path) -> dict[str, Path]:
    base = root / "user_data" / "state"
    out = {"paper": base / "paper", "ai_shadow": base / "ai_shadow"}
    for d in sorted((base / "experiments").glob("EXP_*")):
        out[f"experiments/{d.name}"] = d
    return {k: v for k, v in out.items() if v.exists()}


# ------------------------------------------------------------------ outages
def record_outage(root: Path, start: datetime, end: datetime, cause: str, evidence: str) -> dict[str, Any]:
    """Append one outage (never edited or removed later)."""
    o = {"start": start.astimezone(UTC).isoformat(timespec="seconds"), "end": end.astimezone(UTC).isoformat(timespec="seconds"),
         "minutes": round((end - start).total_seconds() / 60, 1), "cause": cause, "evidence": evidence,
         "recorded_at": datetime.now(UTC).isoformat(timespec="seconds")}
    jp = root / OUTAGES_JSON
    jp.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(jp.read_text()) if jp.exists() else {"outages": []}
    data["outages"].append(o)
    jp.write_text(json.dumps(data, indent=2) + "\n")
    md = root / OUTAGES_MD
    if md.exists():
        h, m = divmod(int(o["minutes"]), 60)
        with md.open("a") as f:
            f.write(f"| {o['start'][:19].replace('T', ' ')} | {o['end'][:19].replace('T', ' ')} | ~{h} h {m} m | all tradebot "
                    f"containers (detected by the scheduler) | {cause} | {evidence} |\n")
    return o


def detect_outage(root: Path, prev_heartbeat: str | None, now: datetime) -> dict[str, Any] | None:
    """Called when the scheduler (re)starts: a heartbeat gap > 10 min means the whole stack was down."""
    if not prev_heartbeat:
        return None
    try:
        prev = datetime.fromisoformat(prev_heartbeat)
    except ValueError:
        return None
    if now - prev < OUTAGE_MIN:
        return None
    return record_outage(root, prev, now, "stack offline (host asleep/shut down, Docker stopped, or scheduler crash)",
                         "scheduler heartbeat gap in user_data/state/scheduler.json; bots auto-restarted (restart: unless-stopped)")


# ------------------------------------------------------------------ integrity
def quick_check(db: Path) -> str:
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10) as c:
            r = c.execute("PRAGMA quick_check").fetchone()
        return str(r[0]) if r else "no result"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}: {exc}"


def integrity(root: Path) -> dict[str, Any]:
    res: dict[str, str] = {}
    for label, d in state_dirs(root).items():
        for db in sorted(d.glob("*.sqlite")):
            res[f"{label}/{db.name}"] = quick_check(db)
    bad = {k: v for k, v in res.items() if v != "ok"}
    return {"checked": len(res), "ok": not bad, "problems": bad}


# ------------------------------------------------------------------ backups
def verify_snapshot(snap: Path) -> list[str]:
    problems = []
    try:
        man = json.loads((snap / "MANIFEST.json").read_text())
    except Exception:
        return [f"{snap}: manifest missing/unreadable"]
    for name in man.get("files", []):
        p = snap / name
        if not p.exists():
            problems.append(f"{snap.name}/{name}: missing")
        elif name.endswith(".sqlite"):
            try:
                with sqlite3.connect(f"file:{p}?mode=ro", uri=True) as c:
                    r = c.execute("PRAGMA integrity_check").fetchone()[0]
                if r != "ok":
                    problems.append(f"{snap.name}/{name}: integrity {r}")
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{snap.name}/{name}: {type(exc).__name__}")
    return problems


def latest_snapshots(root: Path) -> dict[str, Path | None]:
    out: dict[str, Path | None] = {}
    for label in state_dirs(root):
        base = root / "user_data" / "backups" / label
        snaps = sorted(p for p in base.iterdir() if p.is_dir()) if base.exists() else []
        out[label] = snaps[-1] if snaps else None
    return out


def verify_latest_backups(root: Path, max_age: timedelta = timedelta(hours=30), now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    res: dict[str, Any] = {}
    for label, snap in latest_snapshots(root).items():
        if snap is None:
            res[label] = {"ok": False, "problem": "no snapshot"}
            continue
        try:
            created = datetime.strptime(snap.name, "%Y%m%dT%H%MZ").replace(tzinfo=UTC)
        except ValueError:
            created = None
        probs = verify_snapshot(snap)
        stale = created is None or now - created > max_age
        res[label] = {"ok": not probs and not stale, "snapshot": snap.name, "problems": probs + (["older than 30 h"] if stale else [])}
    return {"ok": all(v["ok"] for v in res.values()) and bool(res), "accounts": res}


def restore_test(root: Path, now: datetime | None = None) -> dict[str, Any]:
    """Restore every latest snapshot into a temporary directory and open the restored databases (live state untouched)."""
    from trademind.backup import restore

    now = now or datetime.now(UTC)
    out: dict[str, Any] = {"at": now.isoformat(timespec="seconds"), "accounts": {}}
    with tempfile.TemporaryDirectory() as tmp:
        troot = Path(tmp)
        for label, snap in latest_snapshots(root).items():
            if snap is None:
                out["accounts"][label] = {"ok": False, "problem": "no snapshot"}
                continue
            try:
                files = restore(troot, label, snap)
                tables = {}
                for name in files:
                    if name.endswith(".sqlite"):
                        with sqlite3.connect(troot / "user_data" / "state" / label / name) as c:
                            tables[name] = c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
                out["accounts"][label] = {"ok": all(v > 0 for v in tables.values()) and bool(tables), "snapshot": snap.name,
                                          "tables": tables}
            except Exception as exc:  # noqa: BLE001
                out["accounts"][label] = {"ok": False, "problem": f"{type(exc).__name__}: {exc}"}
    out["ok"] = bool(out["accounts"]) and all(v["ok"] for v in out["accounts"].values())
    p = root / RESTORE_TEST
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2) + "\n")
    return out


# ------------------------------------------------------------------ data / disk
def latest_candle(root: Path, pair: str = "BTC_USDT", tf: str = "15m") -> datetime | None:
    p = root / "user_data" / "data" / "binance" / f"{pair}-{tf}.feather"
    if not p.exists():
        return None
    try:
        import pandas as pd

        d = pd.read_feather(p, columns=["date"])["date"].max()
        return d.to_pydatetime().astimezone(UTC)
    except Exception:
        return None


def disk(root: Path) -> dict[str, Any]:
    u = shutil.disk_usage(root)
    return {"free_gb": round(u.free / 1e9, 1), "free_frac": round(u.free / u.total, 3),
            "ok": u.free / u.total >= 0.10 and u.free >= 5e9}
