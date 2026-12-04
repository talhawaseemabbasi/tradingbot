from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from trademind.backup import backup, restore
from trademind.risk.state import RiskStateStore
from trademind.scheduler import Scheduler

NOW = datetime(2026, 12, 7, 0, 30, tzinfo=UTC)  # a Monday


class Capture:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, kind: str, message: str, details: dict | None = None) -> None:
        self.sent.append((kind, message))


def make_root(tmp: Path) -> Path:
    sd = tmp / "user_data" / "state" / "paper"
    sd.mkdir(parents=True)
    (tmp / "config").mkdir()
    (tmp / "config" / "approved_strategies.json").write_text(json.dumps({"strategies": []}))
    return tmp


def trades_db(root: Path, rows: list[tuple]) -> None:  # type: ignore[type-arg]
    db = root / "user_data" / "state" / "paper" / "tradesv3.paper.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE trades (pair TEXT, enter_tag TEXT, exit_reason TEXT, close_profit_abs REAL, "
                  "fee_open_cost REAL, fee_close_cost REAL, open_date TEXT, close_date TEXT, stake_amount REAL, is_open INT)")
        c.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,0)", rows)


def test_watchdog_alerts_on_stale_heartbeat_and_recovery(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    cap = Capture()
    s = Scheduler(root, "paper", cap)  # type: ignore[arg-type]
    s.heartbeat_watch(NOW)  # no heartbeat at all -> alert
    assert cap.sent[-1][0] == "bot_unresponsive"
    s.heartbeat_watch(NOW)  # no duplicate alert
    assert len(cap.sent) == 1
    st = RiskStateStore(root / "user_data" / "state" / "paper" / "risk_state.sqlite")
    st.set("heartbeat", {"ts": NOW.isoformat()}, NOW)
    st.close()
    s.heartbeat_watch(NOW + timedelta(seconds=30))
    assert cap.sent[-1][0] == "bot_recovered"


def test_strategy_monitor_suspends_degraded_strategy_only(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    rows = [("BTC/USDT", "v2:bad", "stop_loss", -0.5, 0.05, 0.05, "2026-11-01 00:00:00", f"2026-11-{d:02d} 00:00:00", 40.0)
            for d in range(1, 26)]
    rows += [("BTC/USDT", "v2:good", "take_profit", 0.4 if i % 3 else -0.2, 0.05, 0.05, "2026-11-01", "2026-11-02", 40.0)
             for i in range(25)]
    trades_db(root, rows)
    cap = Capture()
    Scheduler(root, "paper", cap).strategy_monitor(NOW)  # type: ignore[arg-type]
    status = json.loads((root / "user_data" / "state" / "paper" / "strategy_status.json").read_text())
    assert status["bad"]["state"] == "suspended" and status["good"]["state"] == "active"
    assert any(k == "strategy_suspended" for k, _ in cap.sent)
    # Suspension is sticky: the monitor never re-activates a strategy by itself.
    trades_db_path = root / "user_data" / "state" / "paper" / "tradesv3.paper.sqlite"
    with sqlite3.connect(trades_db_path) as c:
        c.execute("DELETE FROM trades WHERE enter_tag='v2:bad'")
        c.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?,?,0)",
                      [("BTC/USDT", "v2:bad", "tp", 1.0, 0, 0, "2026-11-01", "2026-11-02", 40.0)] * 25)
    Scheduler(root, "paper", cap).strategy_monitor(NOW)  # type: ignore[arg-type]
    assert json.loads((root / "user_data" / "state" / "paper" / "strategy_status.json").read_text())["bad"]["state"] == "suspended"


def test_summary_is_labelled_paper_and_counts(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    trades_db(root, [("BTC/USDT", "v2:x", "tp", 1.5, 0.04, 0.04, "2026-12-06 01:00:00", "2026-12-06 05:00:00", 40.0),
                     ("ETH/USDT", "v2:x", "sl", -0.5, 0.04, 0.04, "2026-12-06 02:00:00", "2026-12-06 06:00:00", 40.0)])
    cap = Capture()
    out = Scheduler(root, "paper", cap).summary(NOW, "daily", 1)  # type: ignore[arg-type]
    assert out["evidence"].startswith("paper") and out["trades"] == 2 and out["win_rate"] == 0.5
    assert out["profit_factor"] == pytest.approx(3.0) and out["fees"] == pytest.approx(0.16)
    assert (root / "reports" / "paper" / "summaries" / "20261207-daily.json").exists()


def test_backup_and_restore_roundtrip(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    st = RiskStateStore(root / "user_data" / "state" / "paper" / "risk_state.sqlite")
    st.set("hwm", 123.0, NOW)
    st.close()
    snap = backup(root, "paper", now=NOW)
    st = RiskStateStore(root / "user_data" / "state" / "paper" / "risk_state.sqlite")
    st.set("hwm", 999.0, NOW)
    st.close()
    files = restore(root, "paper", snap)
    assert "risk_state.sqlite" in files
    st = RiskStateStore(root / "user_data" / "state" / "paper" / "risk_state.sqlite", read_only=True)
    assert st.get("hwm") == 123.0
    st.close()
    with pytest.raises(ValueError):
        restore(root, "live", snap)  # never restore paper state into live


def test_backup_retention(tmp_path: Path) -> None:
    root = make_root(tmp_path)
    for i in range(5):
        backup(root, "paper", keep=3, now=NOW + timedelta(hours=i))
    assert len(list((root / "user_data" / "backups" / "paper").iterdir())) == 3


def test_scheduler_tick_records_heartbeat_and_survives_job_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_root(tmp_path)
    cap = Capture()
    s = Scheduler(root, "paper", cap)  # type: ignore[arg-type]
    monkeypatch.setattr(s, "data_sync", lambda now: (_ for _ in ()).throw(RuntimeError("network down")))
    s.tick(NOW.replace(minute=6))
    st = json.loads((root / "user_data" / "state" / "scheduler.json").read_text())
    assert st["heartbeat"] and "error" in str(st["results"].get("data_sync"))
    assert any(k == "scheduler_job_failed" for k, _ in cap.sent)
