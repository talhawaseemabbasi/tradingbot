"""V4: prospective protocol logic, operational reliability helpers and scheduler alerting (offline, no network)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from trademind import ops
from trademind import prospective as P

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2027, 1, 4, 12, 0, tzinfo=UTC)


class Recorder:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, dict[str, Any]]] = []

    def send(self, kind: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.sent.append((kind, message, details or {}))

    def kinds(self) -> list[str]:
        return [k for k, _, _ in self.sent]


# ------------------------------------------------------------------ protocol
def test_protocol_is_preregistered_with_one_powered_confirmatory_test_per_experiment() -> None:
    p = P.load_protocol(ROOT)
    conf = p["confirmatory_test"]
    assert conf["alpha_per_experiment"] * len(p["experiments_in_family"]) <= conf["alpha_family"] + 1e-12
    assert set(conf["confirmatory_trades"]) == set(p["experiments_in_family"])
    assert all(n >= 200 for n in conf["confirmatory_trades"].values())  # never below the production minimum
    assert p["counts_as_production_validation"] is False
    ids = sorted(d.name for d in (ROOT / "config" / "experiments").glob("EXP_*"))
    assert sorted(p["experiments_in_family"]) == ids


def test_display_gating_returns_reason_not_number() -> None:
    assert P.gated(0.5, 2, 10) == (None, "needs >= 10 closed trades (has 2)")
    assert P.gated(None, 50, 10) == (None, "undefined for this sample")
    assert P.gated(1.7, 10, 10) == (1.7, None)


def test_schedule_never_makes_day_90_an_approval_and_places_the_single_test_at_the_powered_count() -> None:
    p = P.load_protocol(ROOT)
    start = T0 - timedelta(days=100)
    sch = P.schedule(start, 35, T0, p, "EXP_BO1H_v1")
    ids = {c["id"]: c for c in sch["checkpoints"]}
    assert ids["initial_90d"]["reached"] and ids["trades_30"]["reached"] and not ids["trades_60"]["reached"]
    assert ids["confirmatory"]["kind"].startswith("confirmatory") and "420" in ids["confirmatory"]["due"]
    assert not ids["confirmatory"]["reached"] and sch["next"]["id"] == "trades_60"
    # 200-trade experiments: no separate trades_200 futility look, the confirmatory test is at 200 and needs >= 90 days
    s2 = {c["id"]: c for c in P.schedule(T0 - timedelta(days=30), 250, T0, p, "EXP_BO4H_V3_v1")["checkpoints"]}
    assert "trades_200" not in s2 and not s2["confirmatory"]["reached"]


def _exp(eid: str, start: datetime, pnl: list[float], days: float) -> dict[str, Any]:
    return {"experiment_id": eid, "started_at": start.isoformat(), "closed_trades": len(pnl), "days_elapsed": days,
            "_closed_pnl": pnl}


def test_checkpoints_are_evaluated_exactly_once_and_futility_only_argues_against(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config" / "prospective_v4.json", tmp_path / "config" / "prospective_v4.json")
    start = T0 - timedelta(days=40)
    losing = list(np.full(30, -0.2) + np.random.default_rng(1).normal(0, 0.05, 30))
    new = P.record_checkpoints(tmp_path, [_exp("EXP_BO4H_v1", start, losing, 40)], T0)
    assert [e["checkpoint"] for e in new] == ["trades_30"]
    res = new[0]["result"]
    assert res["futility"] is True and "p_value" not in res  # no interim p-value is ever computed
    assert P.record_checkpoints(tmp_path, [_exp("EXP_BO4H_v1", start, losing, 40)], T0 + timedelta(hours=1)) == []
    log = P.read_log(tmp_path)
    st = P.validation_status({"experiment_id": "EXP_BO4H_v1", "started_at": start.isoformat()}, log)
    assert st["code"] == "FUTILITY"


def test_confirmatory_test_runs_only_at_its_count_and_after_90_days(tmp_path: Path) -> None:
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config" / "prospective_v4.json", tmp_path / "config" / "prospective_v4.json")
    winners = list(np.random.default_rng(2).normal(0.3, 0.5, 200))
    early = P.record_checkpoints(tmp_path, [_exp("EXP_BO4H_V3_v1", T0 - timedelta(days=60), winners, 60)], T0)
    assert "confirmatory" not in [e["checkpoint"] for e in early]  # 200 trades but < 90 days
    later = P.record_checkpoints(tmp_path, [_exp("EXP_BO4H_V3_v1", T0 - timedelta(days=60), winners, 95)],
                                 T0 + timedelta(days=35))
    conf = [e for e in later if e["checkpoint"] == "confirmatory"]
    assert len(conf) == 1 and conf[0]["result"]["alpha"] == 0.01 and conf[0]["result"]["p_value"] is not None


# ------------------------------------------------------------------ ops
def _state_root(tmp_path: Path) -> Path:
    from trademind.risk.state import RiskStateStore

    root = tmp_path / "root"
    for rel in ("paper", "experiments/EXP_A_v1"):
        d = root / "user_data" / "state" / rel
        d.mkdir(parents=True)
        s = RiskStateStore(d / "risk_state.sqlite")
        s.set("heartbeat", {"ts": T0.isoformat()}, T0)
        s.close()
    (root / "reports" / "ops").mkdir(parents=True)
    (root / "reports" / "ops" / "OUTAGES.md").write_text("# Outage log\n\n| Start | End | Duration | Affected | Cause | Evidence |\n|---|---|---|---|---|---|\n")
    return root


def test_outage_is_detected_from_the_scheduler_heartbeat_gap_and_appended(tmp_path: Path) -> None:
    root = _state_root(tmp_path)
    assert ops.detect_outage(root, (T0 - timedelta(minutes=5)).isoformat(), T0) is None
    o = ops.detect_outage(root, (T0 - timedelta(hours=7)).isoformat(), T0)
    assert o and o["minutes"] == pytest.approx(420)
    assert "~7 h 0 m" in (root / "reports" / "ops" / "OUTAGES.md").read_text()
    assert len(json.loads((root / "reports" / "ops" / "outages.json").read_text())["outages"]) == 1


def test_integrity_backup_verification_and_restore_test(tmp_path: Path) -> None:
    from trademind.backup import backup

    root = _state_root(tmp_path)
    assert ops.integrity(root)["ok"] and ops.integrity(root)["checked"] == 2
    for label in ops.state_dirs(root):
        backup(root, label, now=T0)
    v = ops.verify_latest_backups(root, now=T0 + timedelta(hours=1))
    assert v["ok"] and set(v["accounts"]) == {"paper", "experiments/EXP_A_v1"}
    assert not ops.verify_latest_backups(root, now=T0 + timedelta(hours=40))["ok"]  # stale backups are flagged
    live_before = (root / "user_data" / "state" / "paper" / "risk_state.sqlite").read_bytes()
    rt = ops.restore_test(root, T0)
    assert rt["ok"] and (root / "user_data" / "state" / "paper" / "risk_state.sqlite").read_bytes() == live_before
    # a corrupted snapshot is caught
    snap = ops.latest_snapshots(root)["paper"]
    (snap / "risk_state.sqlite").write_bytes(b"not a database" * 100)
    assert ops.verify_snapshot(snap)


def test_corrupt_live_database_fails_the_integrity_check(tmp_path: Path) -> None:
    root = _state_root(tmp_path)
    (root / "user_data" / "state" / "paper" / "risk_state.sqlite").write_bytes(b"garbage" * 1000)
    res = ops.integrity(root)
    assert not res["ok"] and any("paper" in k for k in res["problems"])


# ------------------------------------------------------------------ scheduler
def _sched(root: Path) -> Any:
    from trademind.scheduler import Scheduler

    return Scheduler(root, "paper", notifier=Recorder())  # type: ignore[arg-type]


def test_missed_daily_jobs_are_caught_up_after_downtime(tmp_path: Path) -> None:
    s = _sched(_state_root(tmp_path))
    s.state["last_runs"]["daily_summary"] = (T0 - timedelta(days=3)).isoformat()
    s.state["last_runs"]["backup"] = (T0 - timedelta(hours=3)).isoformat()
    noon = T0.replace(hour=13)
    assert s._due("daily_summary", noon, timedelta(days=1), 5, 0)  # missed while asleep -> run now
    assert not s._due("backup", noon, timedelta(days=1), 20, 0)  # ran recently -> normal schedule
    assert s._due("integrity", noon, timedelta(days=1), 30, 0)  # never ran -> run immediately


def test_scheduler_startup_records_outage_and_alerts(tmp_path: Path) -> None:
    s = _sched(_state_root(tmp_path))
    s.state["heartbeat"] = (T0 - timedelta(hours=2)).isoformat()
    assert s.startup(T0) is not None and "outage_recovered" in s.notifier.kinds()


def test_simulated_experiment_trades_alert_once_and_are_labelled(tmp_path: Path) -> None:
    root = _state_root(tmp_path)
    db = root / "user_data" / "state" / "experiments" / "EXP_A_v1" / "tradesv3.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE trades (id INTEGER, pair TEXT, is_open INTEGER, open_rate REAL, stake_amount REAL, "
                  "close_profit REAL, close_profit_abs REAL, exit_reason TEXT)")
        c.execute("INSERT INTO trades VALUES (1,'BTC/USDT',1,100.0,10.0,NULL,NULL,NULL)")
    s = _sched(root)
    e = {"experiment_id": "EXP_A_v1", "realized_usdt": 0.0, "closed_trades": 0}
    s._experiment_trades(e)
    assert s.notifier.sent == []  # first run only records the existing trades (no flood after a restart)
    with sqlite3.connect(db) as c:
        c.execute("UPDATE trades SET is_open=0, close_profit=0.02, close_profit_abs=0.2, exit_reason='stop_loss' WHERE id=1")
        c.execute("INSERT INTO trades VALUES (2,'ETH/USDT',1,50.0,8.0,NULL,NULL,NULL)")
    s._experiment_trades({**e, "realized_usdt": 0.2, "closed_trades": 1})
    assert sorted(s.notifier.kinds()) == ["experiment_trade_closed", "experiment_trade_opened"]
    assert all("SIMULATED" in m for _, m, _ in s.notifier.sent)
    s._experiment_trades({**e, "realized_usdt": 0.2, "closed_trades": 1})
    assert len(s.notifier.sent) == 2  # no duplicate alerts


def test_balance_cross_check_alerts_on_unexpected_equity(tmp_path: Path) -> None:
    s = _sched(_state_root(tmp_path))
    ok = {"experiment_id": "EXP_A_v1", "equity": 100.3, "reserved_usdt": 1.0, "tradable_equity_usdt": 99.3, "open_positions": []}
    s._balance_check(ok)
    assert s.notifier.sent == []
    s._balance_check({**ok, "tradable_equity_usdt": 97.0})
    assert s.notifier.kinds() == ["unexpected_balance"]


def test_notifier_is_outbound_only() -> None:
    import inspect

    from trademind import notify

    src = inspect.getsource(notify)
    assert "sendMessage" in src and "getUpdates" not in src and "setWebhook" not in src
    cfgs = [json.loads((ROOT / p).read_text()) for p in ("config.paper.json", "config.live.example.json")]
    assert all(not (c.get("telegram") or {}).get("enabled") for c in cfgs)  # Freqtrade's interactive bot stays off


def test_telegram_token_is_redacted_even_inside_the_bot_url() -> None:
    """V4 defect: a requests error message contains https://api.telegram.org/bot<token>/sendMessage."""
    from trademind.redact import redact_text

    tok = "123456789:AAHfakefakefakefakefakefakefakefake1234"
    out = redact_text(f"Max retries exceeded with url: /bot{tok}/sendMessage (token {tok})")
    assert tok not in out and "REDACTED" in out


def test_every_alert_says_simulated_or_real_money_and_flags_manual_action(caplog: Any) -> None:
    import logging

    from trademind.notify import Notifier

    with caplog.at_level(logging.INFO, logger="trademind.notify"):
        Notifier("paper", token="", chat_id="").send("order_reconciliation_failed", "x")
        Notifier("live", token="", chat_id="").send("halt:max_drawdown", "y")
        Notifier("paper", token="", chat_id="").send("experiment_trade_closed", "z")
    msgs = [r.getMessage() for r in caplog.records]
    assert "SIMULATED, no real money] ACTION REQUIRED order_reconciliation_failed" in msgs[0]
    assert "LIVE - REAL MONEY] RISK WARNING halt:max_drawdown" in msgs[1]
    assert "SIMULATED" in msgs[2] and "ACTION REQUIRED" not in msgs[2]



def test_kill_switch_and_new_halts_alert_once(tmp_path: Path) -> None:
    from trademind.risk import killswitch
    from trademind.risk.state import RiskStateStore

    root = _state_root(tmp_path)
    s = _sched(root)
    s._risk_state_watch()
    assert s.notifier.sent == []
    killswitch.engage(root / "user_data" / "state" / "paper", "test")
    st = RiskStateStore(root / "user_data" / "state" / "experiments" / "EXP_A_v1" / "risk_state.sqlite")
    st.set("halts", {"max_drawdown": {"message": "x"}}, T0)
    st.close()
    s._risk_state_watch()
    s._risk_state_watch()  # no duplicates
    kinds = s.notifier.kinds()
    assert kinds.count("kill_switch") == 1 and kinds.count("halt:max_drawdown") == 1


def test_telegram_setup_writes_env_without_echoing_and_keeps_other_lines(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    import importlib
    import sys as _s

    _s.path.insert(0, str(ROOT / "scripts"))
    ts = importlib.import_module("telegram_setup")
    env = tmp_path / ".env"
    env.write_text("TRADEMIND_API_TOKEN=keepme\nTRADEMIND_TELEGRAM_CHAT_ID=old\n")
    monkeypatch.setattr(ts, "ENV", env)
    tok = "123456789:AAH" + "x" * 32
    monkeypatch.setattr(ts.getpass, "getpass", lambda prompt: tok)
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    replies = {"getMe": {"ok": True, "result": {"username": "tm_bot"}},
               "getUpdates": {"ok": True, "result": [{"message": {"chat": {"id": 42, "type": "private", "first_name": "T"}}}]}}
    monkeypatch.setattr(ts, "call", lambda token, method: replies[method])
    assert ts.main() == 0
    text = env.read_text()
    assert "TRADEMIND_API_TOKEN=keepme" in text and f"TRADEMIND_TELEGRAM_BOT_TOKEN={tok}" in text
    assert "TRADEMIND_TELEGRAM_CHAT_ID=42" in text and "=old" not in text
    assert tok not in capsys.readouterr().out and (env.stat().st_mode & 0o777) == 0o600
