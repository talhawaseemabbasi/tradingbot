"""Consistent backups and restores of TradeMind state (SQLite online-backup API, never a raw copy of a live DB)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

STATE_FILES = ["risk_state.sqlite", "tradesv3.paper.sqlite", "tradesv3.live.sqlite"]
COPY_FILES = ["KILL_SWITCH.json", "strategy_status.json", "ACTIVATION.json"]


def backup(root: Path, mode: str, keep: int = 14, now: datetime | None = None) -> Path:
    now = now or datetime.now(UTC)
    src = root / "user_data" / "state" / mode
    dst = root / "user_data" / "backups" / mode / now.strftime("%Y%m%dT%H%MZ")
    dst.mkdir(parents=True, exist_ok=True)
    done = []
    names = sorted({*STATE_FILES, *(q.name for q in src.glob("*.sqlite"))}) if src.exists() else []
    for name in names:
        p = src / name
        if p.exists():
            with sqlite3.connect(f"file:{p}?mode=ro", uri=True) as s, sqlite3.connect(dst / name) as d:
                s.backup(d)
                # Self-contained snapshot: no -wal/-shm needed to open it (the bot re-enables WAL on open).
                d.execute("PRAGMA journal_mode=DELETE")
            done.append(name)
    for name in COPY_FILES:
        if (src / name).exists():
            shutil.copy2(src / name, dst / name)
            done.append(name)
    for rel in ("config/approved_strategies.json", "config/risk.example.json"):
        if (root / rel).exists():
            (dst / "config").mkdir(exist_ok=True)
            shutil.copy2(root / rel, dst / "config" / Path(rel).name)
    (dst / "MANIFEST.json").write_text(json.dumps({"created_at": now.isoformat(), "mode": mode, "files": done}, indent=2))
    snaps = sorted(p for p in dst.parent.iterdir() if p.is_dir())
    for old in snaps[:-keep]:
        shutil.rmtree(old)
    return dst


def restore(root: Path, mode: str, snapshot: Path) -> list[str]:
    """Restore a snapshot into the state dir. The bot MUST be stopped; existing files are moved aside first."""
    dst = root / "user_data" / "state" / mode
    manifest = json.loads((snapshot / "MANIFEST.json").read_text())
    if manifest.get("mode") != mode:
        raise ValueError(f"snapshot is for mode {manifest.get('mode')}, not {mode}")
    aside = dst.parent / f"{mode}.before-restore-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    if dst.exists():
        shutil.copytree(dst, aside)
    dst.mkdir(parents=True, exist_ok=True)
    for name in manifest["files"]:
        for suffix in ("-wal", "-shm"):
            (dst / f"{name}{suffix}").unlink(missing_ok=True)
        shutil.copy2(snapshot / name, dst / name)
    return manifest["files"]
