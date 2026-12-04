"""Background scheduler + watchdog (runs as the `tradebot-scheduler` container; `python -m trademind.scheduler`).

Jobs (UTC):
* every minute  - heartbeat watchdog: alert if the bot's heartbeat is older than 10 minutes (and on recovery)
* hourly :05    - incremental market-data sync + data-quality manifest
* hourly :15    - strategy degradation monitor (can only SUSPEND approved strategies, never add or loosen)
* daily 00:05   - daily summary (+ weekly on Mondays, monthly on the 1st), paper-evidence report
* daily 00:20   - consistent backup of state databases (14 kept): paper, AI shadow and every experiment account
* every 5 min   - experiment accounts watchdog (stale heartbeat / halt / kill switch / config change / balance cross-check)
                  + SIMULATED trade opened/closed alerts
* hourly :25    - forward experiment status report + evaluation checkpoint detection (config/prospective_v4.json)
* daily 00:30   - SQLite integrity check of every state DB; backup verification (integrity of every snapshot)
* weekly Sun    - restore test of the latest snapshots into a temporary directory (live state untouched)
* hourly :40    - data freshness + disk space
Daily/weekly jobs missed while the host was asleep or Docker was down are caught up on the next start, and the
downtime itself is recorded in reports/ops/OUTAGES.md (scheduler heartbeat gap).
It never places orders, never changes risk limits and never edits the approved-strategy registry.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import subprocess
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from trademind import ops
from trademind.backup import backup
from trademind.notify import Notifier
from trademind.redact import install_redaction
from trademind.research.stats_v2 import bootstrap_mean
from trademind.risk.state import RiskStateStore, parse_iso

logger = logging.getLogger("trademind.scheduler")


class Scheduler:
    def __init__(self, root: Path, mode: str = "paper", notifier: Notifier | None = None) -> None:
        self.root = root
        self.mode = mode
        self.state_dir = root / "user_data" / "state" / mode
        self.state_file = root / "user_data" / "state" / "scheduler.json"
        self.notifier = notifier or Notifier(mode)
        self.state: dict[str, Any] = self._load()
        self.catch_up = {"daily_summary", "paper_report", "backup", "integrity", "backup_verify"}
        self.run_if_never = {"backup", "integrity", "backup_verify", "restore_test"}

    def startup(self, now: datetime | None = None) -> dict[str, Any] | None:
        """On (re)start: record the downtime since the last scheduler heartbeat (host asleep, Docker down, crash)."""
        now = now or datetime.now(UTC)
        self.state["started_at"] = now.isoformat()
        o = ops.detect_outage(self.root, self.state.get("heartbeat"), now)
        if o:
            self.notifier.send("outage_recovered", f"TradeMind stack was OFFLINE {o['start']} -> {o['end']} "
                                                   f"({o['minutes']:.0f} min). Bots restarted automatically; recorded in OUTAGES.md.")
        return o

    # ------------------------------------------------------------------ persistence
    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_file.read_text())
        except Exception:
            return {"last_runs": {}, "alerts": {}}

    def _save(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2, default=str))
        tmp.replace(self.state_file)

    def _due(self, job: str, now: datetime, period: timedelta, at_minute: int = 0, at_hour: int | None = None) -> bool:
        last = self.state["last_runs"].get(job)
        if last is None and job in self.run_if_never:
            return True
        if at_hour is not None and job in self.catch_up and last is not None and \
                now - parse_iso(last) > period + timedelta(hours=2):
            return True  # missed while the host/Docker was down: catch up now instead of skipping a day
        if at_hour is not None and (now.hour != at_hour or now.minute < at_minute):
            return False
        if at_hour is None and now.minute < at_minute:
            return False
        return last is None or now - parse_iso(last) >= period - timedelta(minutes=5)

    def _ran(self, job: str, now: datetime, result: Any = None) -> None:
        self.state["last_runs"][job] = now.isoformat()
        self.state.setdefault("results", {})[job] = result

    # ------------------------------------------------------------------ helpers
    def _trades_db(self) -> Path:
        return self.state_dir / f"tradesv3.{self.mode}.sqlite"

    def closed_trades(self, since: datetime | None = None) -> list[dict[str, Any]]:
        db = self._trades_db()
        if not db.exists():
            return []
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            c.row_factory = sqlite3.Row
            rows = c.execute("SELECT pair, enter_tag, exit_reason, close_profit_abs, fee_open_cost, fee_close_cost, "
                             "open_date, close_date, stake_amount FROM trades WHERE is_open = 0 ORDER BY close_date").fetchall()
        out = [dict(r) for r in rows]
        if since is not None:
            out = [r for r in out if r["close_date"] and datetime.fromisoformat(str(r["close_date"])).replace(tzinfo=UTC) >= since]
        return out

    # ------------------------------------------------------------------ jobs
    def heartbeat_watch(self, now: datetime) -> None:
        db = self.state_dir / "risk_state.sqlite"
        age = None
        if db.exists():
            s = RiskStateStore(db, read_only=True)
            try:
                hb = s.get("heartbeat")
            finally:
                s.close()
            if hb:
                age = (now - parse_iso(hb["ts"])).total_seconds()
        stale = age is None or age > 600
        was = self.state["alerts"].get("bot_unresponsive", False)
        if stale and not was:
            self.notifier.send("bot_unresponsive", f"{self.mode} bot heartbeat missing/stale ({age}s). Check `make status`.")
        if not stale and was:
            self.notifier.send("bot_recovered", f"{self.mode} bot heartbeat is fresh again")
        self.state["alerts"]["bot_unresponsive"] = stale
        self.state["bot_heartbeat_age_s"] = age
        self._risk_state_watch()

    def _risk_state_watch(self) -> None:
        """Alert once when the main bot's kill switch is engaged/released or a new halt appears (all accounts)."""
        from trademind.risk import killswitch

        for label, d in ops.state_dirs(self.root).items():
            kill = killswitch.is_engaged(d)
            key = f"kill_{label}"
            if kill and not self.state["alerts"].get(key):
                self.notifier.send("kill_switch", f"{label}: KILL SWITCH ENGAGED - new entries blocked; existing positions "
                                                  "keep their stops and exits")
            if not kill and self.state["alerts"].get(key):
                self.notifier.send("kill_switch_released", f"{label}: kill switch released")
            self.state["alerts"][key] = kill
            db = d / "risk_state.sqlite"
            halts = []
            if db.exists():
                st = RiskStateStore(db, read_only=True)
                try:
                    halts = sorted(st.get("halts", {}) or {})
                finally:
                    st.close()
            seen = set(self.state["alerts"].get(f"halts_{label}", []))
            for h in halts:
                if h not in seen:
                    self.notifier.send(f"halt:{h}", f"{label}: risk limit reached ({h}) - new entries halted until reviewed")
            self.state["alerts"][f"halts_{label}"] = halts

    def data_sync(self, now: datetime) -> dict[str, Any]:
        # Normally the last 30 days; after a long outage, backfill from the last stored candle so no gap remains.
        last = ops.latest_candle(self.root)
        since = min(now - timedelta(days=30), (last - timedelta(days=1)) if last else now - timedelta(days=30))
        start = since.strftime("%Y%m%d")
        cmd = [sys.executable, str(self.root / "scripts" / "data.py"), "--start", start,
               "--timeframes", "5m", "15m", "1h", "4h", "1d"]
        r = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=1800)
        ok = r.returncode in (0, 2)
        if not ok:
            self.notifier.send("data_sync_failed", f"market-data sync failed (exit {r.returncode}); retried next hour",
                               {"tail": r.stdout[-300:]})
        return {"exit": r.returncode, "from": start}

    def summary(self, now: datetime, period: str, days: int) -> dict[str, Any]:
        since = now - timedelta(days=days)
        trades = self.closed_trades(since)
        pnl = np.array([t["close_profit_abs"] or 0.0 for t in trades])
        fees = float(sum((t["fee_open_cost"] or 0) + (t["fee_close_cost"] or 0) for t in trades))
        eq_rows: list[dict[str, Any]] = []
        halts: dict[str, Any] = {}
        db = self.state_dir / "risk_state.sqlite"
        if db.exists():
            s = RiskStateStore(db, read_only=True)
            try:
                eq_rows = s.query("SELECT ts, equity, unrealized, drawdown FROM equity WHERE ts >= ? ORDER BY ts", (since.isoformat(),))
                halts = s.get("halts", {}) or {}
            finally:
                s.close()
        reg = json.loads((self.root / "config" / "approved_strategies.json").read_text()) \
            if (self.root / "config" / "approved_strategies.json").exists() else {}
        wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
        out = {
            "period": period, "evidence": "live" if self.mode == "live" else "paper (simulated fills)",
            "start": since.isoformat(), "end": now.isoformat(),
            "starting_balance": eq_rows[0]["equity"] if eq_rows else None,
            "ending_balance": eq_rows[-1]["equity"] if eq_rows else None,
            "realized": float(pnl.sum()), "unrealized": eq_rows[-1]["unrealized"] if eq_rows else None, "fees": fees,
            "trades": int(len(pnl)), "wins": int(len(wins)), "losses": int(len(losses)),
            "win_rate": float(len(wins) / len(pnl)) if len(pnl) else None,
            "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
            "max_drawdown": max((r["drawdown"] for r in eq_rows), default=None),
            "strategies": [s["id"] for s in reg.get("strategies", []) if s.get("mode") == "paper"] or ["none (holding cash)"],
            "risk_status": sorted(halts) or "normal",
        }
        d = self.root / "reports" / ("paper" if self.mode == "paper" else "live") / "summaries"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{now.strftime('%Y%m%d')}-{period}.json").write_text(json.dumps(out, indent=2, default=str))
        self.notifier.send(f"{period}_summary", f"{self.mode.upper()} {period} summary", {
            k: out[k] for k in ("realized", "fees", "trades", "win_rate", "profit_factor", "ending_balance", "risk_status")})
        return out

    def strategy_monitor(self, now: datetime) -> dict[str, Any]:
        """Suspend an approved strategy whose PAPER results show statistically clear deterioration."""
        status_path = self.state_dir / "strategy_status.json"
        status = json.loads(status_path.read_text()) if status_path.exists() else {}
        by_tag: dict[str, list[float]] = {}
        for t in self.closed_trades():
            if (t["enter_tag"] or "").startswith("v2:"):
                by_tag.setdefault(t["enter_tag"][3:], []).append((t["close_profit_abs"] or 0.0) / max(t["stake_amount"] or 1, 1e-9))
        for sid, rets in by_tag.items():
            r = np.array(rets)
            boot = bootstrap_mean(r, block=5, n_boot=1000, seed=3) if len(r) >= 20 else {"ci_hi": None}
            eq = np.cumprod(1 + r * 0.1)
            dd = float(np.max(1 - eq / np.maximum.accumulate(eq))) if len(eq) else 0.0
            degraded = (boot.get("ci_hi") is not None and boot["ci_hi"] < 0) or dd > 0.10
            prev = status.get(sid, {}).get("state", "active")
            status[sid] = {"state": "suspended" if degraded or prev == "suspended" else "active",
                           "paper_trades": len(r), "mean_return": float(r.mean()) if len(r) else None,
                           "ci_hi": boot.get("ci_hi"), "drawdown_proxy": dd, "checked_at": now.isoformat()}
            if degraded and prev != "suspended":
                self.notifier.send("strategy_suspended", f"{sid} suspended after degradation in paper trading",
                                   {"trades": len(r), "ci_hi": boot.get("ci_hi")})
        status_path.parent.mkdir(parents=True, exist_ok=True)
        status_path.write_text(json.dumps(status, indent=2))
        return {"strategies": len(status)}

    def experiments_watch(self, now: datetime) -> dict[str, Any]:
        from trademind import experiments as X

        out = {}
        for e in X.summary(self.root, now)["experiments"]:
            eid, st = e["experiment_id"], e["status"]
            if st == "not_started":
                out[eid] = st
                continue
            bad = st in ("stale", "halted") or not e["config_intact"]
            key = f"exp_{eid}"
            was = self.state["alerts"].get(key, False)
            if bad and not was:
                why = ("worker stopped / heartbeat stale" if st == "stale" else
                       f"risk limit reached / halted: {e['halts']}{' + KILL SWITCH' if e['kill_switch'] else ''}"
                       if st == "halted" else "configuration changed")
                self.notifier.send("experiment_problem", f"{eid} (SIMULATED experiment): {why}",
                                   {"heartbeat_age_s": e["heartbeat_age_s"], "halts": e["halts"]})
            if not bad and was:
                self.notifier.send("experiment_recovered", f"{eid}: running again")
            self.state["alerts"][key] = bad
            self._experiment_trades(e)
            self._balance_check(e)
            out[eid] = st
        return out

    def _experiment_trades(self, e: dict[str, Any]) -> None:
        """Alert on new SIMULATED experiment trades (opened/closed). The first run only records what exists."""
        from trademind import experiments as X

        eid = e["experiment_id"]
        db = self.root / "user_data" / "state" / "experiments" / eid / "tradesv3.sqlite"
        if not db.exists():
            return
        with X._ro(db) as c:
            rows = [dict(r) for r in c.execute("SELECT id, pair, is_open, open_rate, stake_amount, close_profit, "
                                               "close_profit_abs, exit_reason FROM trades ORDER BY id")]
        seen = self.state.setdefault("exp_seen", {})
        prev = seen.get(eid)
        cur = {"open": sorted(r["id"] for r in rows), "closed": sorted(r["id"] for r in rows if not r["is_open"])}
        seen[eid] = cur
        if prev is None:
            return
        label = f"{eid} [SIMULATED - experimental paper, not real money]"
        for r in rows:
            if r["id"] not in prev["open"]:
                self.notifier.send("experiment_trade_opened", f"{label}: {r['pair']} entry @ {r['open_rate']:.6g}",
                                   {"stake_usdt": round(r["stake_amount"] or 0, 4)})
            if not r["is_open"] and r["id"] not in prev["closed"]:
                self.notifier.send("experiment_trade_closed", f"{label}: {r['pair']} closed ({r['exit_reason']})",
                                   {"simulated_pnl_usdt": round(r["close_profit_abs"] or 0, 4),
                                    "simulated_return": f"{(r['close_profit'] or 0):.2%}",
                                    "account_realized_usdt": round(e["realized_usdt"], 4),
                                    "closed_trades": e["closed_trades"]})

    def _balance_check(self, e: dict[str, Any], tol: float = 0.5) -> None:
        """Cross-check two independent equity computations (risk engine vs trade DB). A mismatch = unexpected balance."""
        if e.get("tradable_equity_usdt") is None or e.get("equity") is None or e.get("open_positions"):
            return  # unrealized P&L moves between the two samples while positions are open
        diff = abs((e["equity"] - e["reserved_usdt"]) - e["tradable_equity_usdt"])
        key = f"balance_{e['experiment_id']}"
        if diff > tol and not self.state["alerts"].get(key):
            self.notifier.send("unexpected_balance", f"{e['experiment_id']} (SIMULATED): equity mismatch {diff:.4f} USDT "
                                                     "between risk engine and trade DB - investigate")
        self.state["alerts"][key] = diff > tol

    def experiments_report(self, now: datetime) -> dict[str, Any]:
        from trademind import experiments as X

        s = X.write_report(self.root, now)
        for cp in s.get("new_checkpoints") or []:
            res = cp.get("result") or {}
            self.notifier.send("evaluation_checkpoint_reached",
                               f"{cp['experiment_id']} reached checkpoint {cp['checkpoint']} "
                               f"({cp['closed_trades']} closed trades, day {cp['days_elapsed']}) - SIMULATED experiment",
                               {k: v for k, v in res.items() if k in ("test", "n", "futility", "significant", "p_value")})
        return {e["experiment_id"]: e["closed_trades"] for e in s["experiments"]}

    def experiments_digest(self, now: datetime, period: str) -> dict[str, Any] | None:
        """Daily performance summary / weekly strategy comparison of the experiment accounts (descriptive only)."""
        from trademind import experiments as X

        if period == "weekly" and now.weekday() != 0:
            return None
        if period == "monthly" and now.day != 1:
            return None
        lines = []
        for e in X.summary(self.root, now)["experiments"]:
            if e["status"] == "not_started":
                continue
            pf = "n/a" if e.get("profit_factor") is None else f"{e['profit_factor']:.2f}"
            lines.append(f"{e['experiment_id']}: {e['status']}, day {e['days_elapsed']:.0f}, {e['closed_trades']} trades, "
                         f"net {e['net_pnl_usdt']:+.2f} USDT, PF {pf}, maxDD {e['max_drawdown'] or 0:.1%}")
        title = {"daily": "daily experiment summary", "weekly": "weekly strategy comparison",
                 "monthly": "monthly experiment summary"}[period]
        self.notifier.send(f"experiments_{period}", f"{title} - SIMULATED experimental paper (descriptive, not validation)",
                           {"accounts": "\n" + "\n".join(lines)})
        return {"accounts": len(lines)}

    def integrity_job(self, now: datetime) -> dict[str, Any]:
        res = ops.integrity(self.root)
        if not res["ok"]:
            self.notifier.send("db_integrity_failed", "SQLite integrity check failed - stop and restore (BACKUP_AND_RECOVERY.md)",
                               {"problems": json.dumps(res["problems"])[:400]})
        return res

    def backup_verify(self, now: datetime) -> dict[str, Any]:
        res = ops.verify_latest_backups(self.root, now=now)
        if not res["ok"]:
            bad = {k: v for k, v in res["accounts"].items() if not v["ok"]}
            self.notifier.send("backup_failed", "backup verification failed", {"accounts": json.dumps(bad)[:400]})
        return {"ok": res["ok"]}

    def restore_job(self, now: datetime) -> dict[str, Any] | None:
        if now.weekday() != 6 and self.state["last_runs"].get("restore_test"):
            return None
        res = ops.restore_test(self.root, now)
        if not res["ok"]:
            self.notifier.send("backup_failed", "weekly restore test FAILED", {"detail": json.dumps(res["accounts"])[:400]})
        return {"ok": res["ok"]}

    def health_job(self, now: datetime) -> dict[str, Any]:
        d = ops.disk(self.root)
        last = ops.latest_candle(self.root)
        age_h = (now - last).total_seconds() / 3600 if last else None
        stale = age_h is None or age_h > 3
        if not d["ok"] and not self.state["alerts"].get("disk_low"):
            self.notifier.send("disk_low", f"low disk space: {d['free_gb']} GB free ({d['free_frac']:.0%})")
        if stale and not self.state["alerts"].get("data_stale"):
            self.notifier.send("data_stale", f"stored market data is stale ({age_h if age_h is None else round(age_h, 1)} h)")
        self.state["alerts"]["disk_low"], self.state["alerts"]["data_stale"] = not d["ok"], stale
        return {**d, "data_age_h": None if age_h is None else round(age_h, 2)}

    def backups(self, now: datetime) -> list[str]:
        out, failed = [], []
        labels = [self.mode] + ([m for m in ops.state_dirs(self.root) if m != self.mode] if self.mode == "paper" else [])
        for m in labels:
            try:
                snap = backup(self.root, m, now=now)
                probs = ops.verify_snapshot(snap)
                (failed.extend(probs) if probs else out.append(str(snap)))
            except Exception as exc:  # one failing account must not stop the others
                failed.append(f"{m}: {type(exc).__name__}: {exc}")
        if failed:
            self.notifier.send("backup_failed", f"{len(failed)} backup problem(s)", {"detail": "; ".join(failed)[:400]})
        return out

    def paper_report(self, now: datetime) -> dict[str, Any]:
        r = subprocess.run([sys.executable, str(self.root / "scripts" / "tm.py"), "paper-report"], cwd=self.root,
                           capture_output=True, text=True, timeout=300)
        return {"exit": r.returncode}

    # ------------------------------------------------------------------ loop
    def tick(self, now: datetime | None = None) -> None:
        now = now or datetime.now(UTC)
        jobs = [
            ("heartbeat_watch", timedelta(minutes=1), 0, None, self.heartbeat_watch),
            ("data_sync", timedelta(hours=1), 5, None, self.data_sync),
            ("strategy_monitor", timedelta(hours=1), 15, None, self.strategy_monitor),
            ("daily_summary", timedelta(days=1), 5, 0, lambda n: self.summary(n, "daily", 1)),
            ("weekly_summary", timedelta(days=7), 6, 0, lambda n: self.summary(n, "weekly", 7) if n.weekday() == 0 else None),
            ("monthly_summary", timedelta(days=28), 7, 0, lambda n: self.summary(n, "monthly", 30) if n.day == 1 else None),
            ("paper_report", timedelta(days=1), 10, 0, self.paper_report),
            ("backup", timedelta(days=1), 20, 0, self.backups),
            ("experiments_watch", timedelta(minutes=5), 0, None, self.experiments_watch),
            ("experiments_report", timedelta(hours=1), 25, None, self.experiments_report),
            ("experiments_daily", timedelta(days=1), 8, 0, lambda n: self.experiments_digest(n, "daily")),
            ("experiments_weekly", timedelta(days=7), 9, 0, lambda n: self.experiments_digest(n, "weekly")),
            ("experiments_monthly", timedelta(days=28), 10, 0, lambda n: self.experiments_digest(n, "monthly")),
            ("integrity", timedelta(days=1), 30, 0, self.integrity_job),
            ("backup_verify", timedelta(days=1), 35, 0, self.backup_verify),
            ("restore_test", timedelta(days=1), 45, 0, self.restore_job),
            ("health", timedelta(hours=1), 40, None, self.health_job),
        ]
        for name, period, minute, hour, fn in jobs:
            if not self._due(name, now, period, minute, hour):
                continue
            try:
                res = fn(now)
                if res is not None or name == "heartbeat_watch":
                    self._ran(name, now, res)
            except Exception as exc:
                logger.exception("job %s failed", name)
                self.notifier.send("scheduler_job_failed", f"{name}: {type(exc).__name__}", {"trace": traceback.format_exc()[-300:]})
                self._ran(name, now, {"error": repr(exc)})
        self.state["heartbeat"] = now.isoformat()
        self.state["next_runs"] = {"data_sync": "hourly at :05", "strategy_monitor": "hourly at :15",
                                   "summaries": "daily 00:05 UTC (weekly Mon, monthly 1st)", "backup": "daily 00:20 UTC",
                                   "experiments_report": "hourly at :25", "integrity": "daily 00:30 UTC",
                                   "backup_verify": "daily 00:35 UTC", "restore_test": "weekly Sunday 00:45 UTC",
                                   "experiment_digest": "daily 00:08 UTC, weekly comparison Mondays 00:09 UTC",
                                   "health": "hourly at :40",
                                   "freqai_retrain": "inside the bot every 24h (live_retrain_hours)"}
        self._save()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    install_redaction()
    root = Path(os.environ.get("TRADEMIND_ROOT", Path.cwd()))
    sched = Scheduler(root, os.environ.get("TRADEMIND_MODE", "paper"))
    sched.notifier.send("scheduler_started", f"{sched.mode} scheduler/watchdog started")
    try:
        sched.startup()
    except Exception:
        logger.exception("outage detection failed")
    while True:
        sched.tick()
        time.sleep(30)


if __name__ == "__main__":
    main()
