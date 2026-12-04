"""V3 forward (prospective) experiment accounts: ledger, integrity checks and read-only status.

Each account is a separate Freqtrade dry-run bot (config/experiments/<ID>/) with its own trade DB and risk state
under user_data/state/experiments/<ID>/. This module only READS those databases (sqlite mode=ro) - it must run
inside the Docker VM (scheduler/API containers or `docker compose exec`) because SQLite WAL files cannot be shared
safely across the host/VM boundary.

Evidence label: "experimental paper". These results never count as approved production validation; nothing here
promotes a strategy. Undefined statistics (e.g. a profit factor with no losing trade) are reported as null.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

EVIDENCE = "experimental paper"
LEDGER = Path("reports/research_v3/forward_ledger.json")
GAP = timedelta(minutes=15)  # equity is sampled every 5 min while the bot runs; a longer gap = downtime
CODE_FILES = [
    "user_data/strategies/TradeMindV2Strategy.py", "backend/trademind/ft/base_strategy.py",
    "backend/trademind/ft/v2_frames.py", "backend/trademind/decision.py",
    "backend/trademind/research/strategies_v2.py", "backend/trademind/research/features_v2.py",
    "backend/trademind/research/regimes_v2.py", "backend/trademind/research_v3/strategies_v3.py",
    "backend/trademind/risk/engine.py", "backend/trademind/risk/config.py", "backend/trademind/risk/sizing.py",
]


def code_fingerprint(root: Path) -> str:
    h = hashlib.sha256()
    for rel in CODE_FILES:
        p = root / rel
        h.update(rel.encode())
        h.update(p.read_bytes() if p.exists() else b"<missing>")
    return h.hexdigest()


def manifests(root: Path) -> dict[str, dict[str, Any]]:
    out = {}
    for d in sorted((root / "config" / "experiments").glob("EXP_*")):
        try:
            out[d.name] = json.loads((d / "MANIFEST.json").read_text())
        except Exception as e:  # keep the account visible: config_intact becomes False and the watchdog alerts
            out[d.name] = {"manifest_error": f"{type(e).__name__}: {e}"}
    return out


def _cfg_hash(root: Path, exp_id: str) -> str | None:
    d = root / "config" / "experiments" / exp_id
    try:
        digest = {n: hashlib.sha256(json.dumps(json.loads((d / n).read_text()), sort_keys=True).encode()).hexdigest()
                  for n in ("registry.json", "risk.json", "override.json")}
    except Exception:
        return None
    return hashlib.sha256(json.dumps(digest, sort_keys=True).encode()).hexdigest()


def read_ledger(root: Path) -> dict[str, Any]:
    p = root / LEDGER
    try:
        return json.loads(p.read_text())
    except Exception:
        return {"_comment": "Append-only start ledger of V3 forward experiments. Never edit by hand.", "experiments": {}}


def record_start(root: Path, exp_id: str, started_at: datetime, container: str, note: str = "") -> bool:
    """Record an experiment start once. Returns False if it was already recorded (starts are never moved)."""
    led = read_ledger(root)
    if exp_id in led["experiments"]:
        return False
    man = manifests(root).get(exp_id)
    if man is None:
        raise ValueError(f"unknown experiment {exp_id}")
    led["experiments"][exp_id] = {
        "started_at": started_at.astimezone(UTC).isoformat(timespec="seconds"), "container": container,
        "config_hash": man["config_hash"], "code_fingerprint": code_fingerprint(root),
        "min_days": man.get("min_days", 90), "virtual_balance_usdt": man.get("virtual_balance_usdt", 100),
        "evidence_label": EVIDENCE, "counts_as_production_validation": False, "note": note, "events": [],
    }
    p = root / LEDGER
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(led, indent=2) + "\n")
    return True


def record_event(root: Path, exp_id: str, ts: datetime, kind: str, message: str) -> None:
    """Append an operational event (restart for a code fix, outage, version change) to the ledger."""
    led = read_ledger(root)
    e = led["experiments"].get(exp_id)
    if e is None:
        raise ValueError(f"{exp_id} has not started")
    e.setdefault("events", []).append({"ts": ts.astimezone(UTC).isoformat(timespec="seconds"), "kind": kind,
                                       "message": message, "code_fingerprint": code_fingerprint(root)})
    (root / LEDGER).write_text(json.dumps(led, indent=2) + "\n")


def _ro(db: Path) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    d = datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _trade_stats(closed: list[dict[str, Any]], balance: float) -> dict[str, Any]:
    pnl = np.array([t["close_profit_abs"] or 0.0 for t in closed], dtype=float)
    rets = np.array([t["close_profit"] or 0.0 for t in closed], dtype=float)
    n = len(pnl)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    eq = balance + np.concatenate([[0.0], np.cumsum(pnl)])
    dd = float(np.max(1 - eq / np.maximum.accumulate(eq))) if n else 0.0
    return {
        "closed_trades": n, "wins": int(len(wins)), "losses": int(len(losses)),
        "win_rate": float(len(wins) / n) if n else None,
        "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
        "expectancy_usdt": float(pnl.mean()) if n else None,
        "mean_trade_return": float(rets.mean()) if n else None,
        "trade_return_sd": float(rets.std(ddof=1)) if n > 1 else None,
        "realized_usdt": float(pnl.sum()), "realized_return": float(pnl.sum() / balance),
        "max_drawdown_realized": dd,
        "fees_usdt": float(sum((t["fee_open_cost"] or 0) + (t["fee_close_cost"] or 0) for t in closed)),
        "statistically_meaningful": n >= 30,
    }


def account_status(root: Path, exp_id: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    man = manifests(root).get(exp_id, {})
    led = read_ledger(root)["experiments"].get(exp_id)
    state = root / "user_data" / "state" / "experiments" / exp_id
    balance = float(man.get("virtual_balance_usdt", 100))
    out: dict[str, Any] = {
        "experiment_id": exp_id, "evidence": EVIDENCE, "counts_as_production_validation": False,
        "strategies": [{k: e[k] for k in ("id", "family", "tf", "params", "allowed_regimes")} for e in man.get("entries", [])],
        "virtual_balance_usdt": balance, "started_at": led["started_at"] if led else None,
        "config_hash": man.get("config_hash"), "errors": [f"manifest unreadable: {man['manifest_error']}"] if "manifest_error" in man else [],
    }
    cur_hash = _cfg_hash(root, exp_id)
    out["config_intact"] = bool(led) and cur_hash == led["config_hash"] == man.get("config_hash")
    if led and cur_hash != led["config_hash"]:
        out["errors"].append("configuration changed since start (results after the change belong to a new version)")
    fp = code_fingerprint(root)
    out["code_changed_since_start"] = bool(led) and fp != led["code_fingerprint"] and \
        fp not in {e.get("code_fingerprint") for e in led.get("events", []) if e.get("kind") == "code_update"}
    start = _dt(led["started_at"]) if led else None
    days = (now - start).total_seconds() / 86400 if start else 0.0
    out["days_elapsed"] = round(days, 2)
    out["days_remaining_to_minimum"] = round(max(0.0, float(led["min_days"]) - days), 2) if led else None
    trades_db = state / "tradesv3.sqlite"
    closed: list[dict[str, Any]] = []
    open_t: list[dict[str, Any]] = []
    if trades_db.exists():
        try:
            with _ro(trades_db) as c:
                rows = [dict(r) for r in c.execute(
                    "SELECT id, pair, is_open, enter_tag, exit_reason, open_date, close_date, open_rate, close_rate, "
                    "amount, stake_amount, close_profit, close_profit_abs, fee_open_cost, fee_close_cost FROM trades ORDER BY id")]
            closed = [r for r in rows if not r["is_open"]]
            open_t = [r for r in rows if r["is_open"]]
        except Exception as exc:
            out["errors"].append(f"trade DB unreadable: {type(exc).__name__}")
    else:
        out["errors"].append("no trade database yet")
    out.update(_trade_stats(closed, balance))
    out["open_positions"] = [{k: t[k] for k in ("pair", "enter_tag", "open_date", "open_rate", "stake_amount")} for t in open_t]
    out["recent_trades"] = [{k: t[k] for k in ("pair", "enter_tag", "exit_reason", "open_date", "close_date", "close_profit",
                                                "close_profit_abs")} for t in closed[-20:]]
    risk_db = state / "risk_state.sqlite"
    out.update({"equity": None, "unrealized_usdt": None, "max_drawdown_sampled": None, "heartbeat_age_s": None,
                "halts": None, "kill_switch": (state / "KILL_SWITCH.json").exists(), "downtime_hours": None,
                "uptime_fraction": None, "outages": []})
    if risk_db.exists():
        try:
            with _ro(risk_db) as c:
                eq = [dict(r) for r in c.execute("SELECT ts, equity, unrealized, drawdown FROM equity ORDER BY ts")]
                kv = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM kv")}
            hb = kv.get("heartbeat") or {}
            out["heartbeat_age_s"] = round((now - _dt(hb["ts"])).total_seconds()) if hb.get("ts") else None  # type: ignore[operator]
            out["halts"] = sorted(kv.get("halts") or {})
            out["process_blocks"] = hb.get("process_blocks")
            if eq:
                out["equity"] = eq[-1]["equity"]
                out["unrealized_usdt"] = eq[-1]["unrealized"]
                out["max_drawdown_sampled"] = max(r["drawdown"] for r in eq)
            if start:
                ts = [start] + [_dt(r["ts"]) for r in eq if _dt(r["ts"]) >= start] + [now]  # type: ignore[operator]
                gaps = [(a, b) for a, b in zip(ts[:-1], ts[1:], strict=True) if b - a > GAP]  # type: ignore[operator]
                down = sum(((b - a) for a, b in gaps), timedelta(0))  # type: ignore[operator]
                span = now - start
                out["downtime_hours"] = round(down.total_seconds() / 3600, 2)
                out["uptime_fraction"] = round(1 - down / span, 4) if span.total_seconds() > 0 else None
                out["outages"] = [{"from": a.isoformat(timespec="seconds"), "to": b.isoformat(timespec="seconds"),  # type: ignore[union-attr]
                                   "hours": round((b - a).total_seconds() / 3600, 2)} for a, b in gaps][-20:]  # type: ignore[operator]
        except Exception as exc:
            out["errors"].append(f"risk state unreadable: {type(exc).__name__}")
    else:
        out["errors"].append("no risk state yet")
    hb_age = out["heartbeat_age_s"]
    out["status"] = ("not_started" if not led else "halted" if out["halts"] or out["kill_switch"]
                     else "stale" if hb_age is None or hb_age > 600 else "running")
    out["verdict"] = ("INCONCLUSIVE - minimum observation period not reached" if not led or days < float(led["min_days"])
                      else "INCONCLUSIVE - fewer than 30 closed trades" if out["closed_trades"] < 30
                      else "OBSERVED - evaluate against the pre-registered forward criteria")
    return out


def summary(root: Path, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    return {"generated_at": now.isoformat(timespec="seconds"), "evidence": EVIDENCE,
            "note": ("Experimental research accounts (simulated fills, 100 USDT virtual each). They do not count as "
                     "approved production validation and never promote a strategy automatically."),
            "experiments": [account_status(root, e, now) for e in manifests(root)]}


def write_report(root: Path, now: datetime | None = None) -> dict[str, Any]:
    """reports/research_v3/forward_status.json (latest) + forward_daily.jsonl (one line per UTC day)."""
    s = summary(root, now)
    out = root / "reports" / "research_v3" / "forward_status.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(s, indent=2, default=str) + "\n")
    day = s["generated_at"][:10]
    daily = out.with_name("forward_daily.jsonl")
    seen = {json.loads(line)["date"] for line in daily.read_text().splitlines() if line.strip()} if daily.exists() else set()
    if day not in seen:
        with daily.open("a") as f:
            f.write(json.dumps({"date": day, "experiments": {e["experiment_id"]: {
                k: e[k] for k in ("status", "days_elapsed", "closed_trades", "realized_usdt", "equity", "win_rate",
                                  "profit_factor", "max_drawdown_sampled", "downtime_hours")} for e in s["experiments"]}},
                default=str) + "\n")
    return s
