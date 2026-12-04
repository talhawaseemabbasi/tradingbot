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
    "backend/trademind/ft/order_journal.py",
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


TF_SECONDS = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
LABELS = {
    "EXP_BO1H_v1": "V2 breakout 1h (C_breakout n55, volume z 1.5, 2xATR stop)",
    "EXP_BO4H_v1": "V2 breakout 4h (C_breakout n20, volume z 1.5, 3xATR stop)",
    "EXP_MOM4H_v1": "V2 momentum 4h (D_momentum roc48, z 2.0, 3xATR stop)",
    "EXP_ADAPT4H_v1": "V2 adaptive 4h (regime-gated A/C/D/E members)",
    "EXP_BO4H_V3_v1": "V3 breakout 4h (C3_breakout n20, Donchian-half exit, 2xATR stop)",
}


def _tradable_ratio(root: Path) -> float:
    try:
        return float(json.loads((root / "config.paper.json").read_text()).get("tradable_balance_ratio", 1.0))
    except Exception:
        return 1.0


def _gate(out: dict[str, Any], key: str, value: Any, n: int, min_n: int, what: str = "closed trades") -> None:
    from trademind.prospective import gated

    v, why = gated(value, n, min_n, what)
    out[key] = v
    if why:
        out.setdefault("unavailable", {})[key] = why


def _trade_stats(closed: list[dict[str, Any]], balance: float, mins: dict[str, int]) -> dict[str, Any]:
    pnl = np.array([t["close_profit_abs"] or 0.0 for t in closed], dtype=float)
    rets = np.array([t["close_profit"] or 0.0 for t in closed], dtype=float)
    n = len(pnl)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    out: dict[str, Any] = {
        "closed_trades": n, "wins": int(len(wins)), "losses": int(len(losses)),
        "realized_usdt": float(pnl.sum()),
        "fees_closed_usdt": float(sum((t["fee_open_cost"] or 0) + (t["fee_close_cost"] or 0) for t in closed)),
        "statistically_meaningful": n >= 200,
        "_closed_pnl": [float(x) for x in pnl],
    }
    _gate(out, "win_rate", float(len(wins) / n) if n else None, n, mins["win_rate_min_closed_trades"])
    _gate(out, "profit_factor", float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None, n,
          mins["profit_factor_min_closed_trades"])
    _gate(out, "expectancy_usdt", float(pnl.mean()) if n else None, n, mins["expectancy_min_closed_trades"])
    _gate(out, "mean_trade_return", float(rets.mean()) if n else None, n, mins["expectancy_min_closed_trades"])
    sd = float(rets.std(ddof=1)) if n > 1 else 0.0
    _gate(out, "per_trade_sharpe", float(rets.mean() / sd) if sd > 0 else None, n, mins["per_trade_sharpe_min_closed_trades"])
    return out


def _union_seconds(intervals: list[tuple[datetime, datetime]]) -> float:
    total, cur_s, cur_e = 0.0, None, None
    for s, e in sorted(intervals):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += (cur_e - cur_s).total_seconds()  # type: ignore[operator]
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += (cur_e - cur_s).total_seconds()  # type: ignore[operator]
    return total


def _execution_quality(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Simulated-fill quality: fill vs requested price (bp, positive = adverse). Dry-run fills are simulated."""
    ent = [(r["open_rate"] / r["open_rate_requested"] - 1) * 1e4 for r in rows
           if r.get("open_rate") and r.get("open_rate_requested")]
    ext = [(1 - r["close_rate"] / r["close_rate_requested"]) * 1e4 for r in rows
           if not r["is_open"] and r.get("close_rate") and r.get("close_rate_requested")]
    reasons: dict[str, int] = {}
    for r in rows:
        if not r["is_open"]:
            reasons[r["exit_reason"] or "unknown"] = reasons.get(r["exit_reason"] or "unknown", 0) + 1
    return {"basis": "simulated dry-run fills (Freqtrade); not exchange executions",
            "entries_measured": len(ent), "entry_slippage_bp_mean": float(np.mean(ent)) if ent else None,
            "exits_measured": len(ext), "exit_slippage_bp_mean": float(np.mean(ext)) if ext else None,
            "exit_reasons": reasons}


def _base_tf_seconds(root: Path) -> int | None:
    try:
        return TF_SECONDS.get(json.loads((root / "config.paper.json").read_text()).get("timeframe", "15m"))
    except Exception:
        return None


def _coverage(decisions: list[tuple[str, str]], tf_s: int | None, pairs: list[str], start: datetime | None,
              now: datetime, lag_s: int = 180) -> dict[str, Any]:
    """Share of closed execution candles since start that the bot evaluated. Decision rows carry the CLOSE time of the
    execution candle (15m); one decision per pair per candle is expected. Candles closed < lag_s ago are not yet due."""
    if not tf_s or not start or not pairs:
        return {"decision_coverage": None, "candles_expected": 0, "candles_evaluated": 0}
    first = (int(start.timestamp()) // tf_s + 1) * tf_s
    last = (int(now.timestamp() - lag_s) // tf_s) * tf_s
    expected = max(0, (last - first) // tf_s + 1) * len(pairs)
    seen = set()
    for pair, candle in decisions:
        d = _dt(candle)
        if d is not None and first <= d.timestamp() <= last:
            seen.add((pair, int(d.timestamp())))
    return {"decision_coverage": round(min(1.0, len(seen) / expected), 4) if expected else None,
            "candles_expected": int(expected), "candles_evaluated": len(seen), "coverage_basis": "15m execution candles"}


def account_status(root: Path, exp_id: str, now: datetime | None = None) -> dict[str, Any]:
    from trademind import prospective as P

    now = now or datetime.now(UTC)
    proto = P.load_protocol(root)
    mins = proto["display_minimums"]
    man = manifests(root).get(exp_id, {})
    led = read_ledger(root)["experiments"].get(exp_id)
    state = root / "user_data" / "state" / "experiments" / exp_id
    balance = float(man.get("virtual_balance_usdt", 100))
    ratio = _tradable_ratio(root)
    tfs = sorted({e["tf"] for e in man.get("entries", [])})
    out: dict[str, Any] = {
        "experiment_id": exp_id, "version": exp_id.rsplit("_", 1)[-1], "label": LABELS.get(exp_id, exp_id),
        "evidence": EVIDENCE, "counts_as_production_validation": False, "simulated": True,
        "strategies": [{k: e[k] for k in ("id", "family", "tf", "params", "allowed_regimes", "frozen_hash")}
                       for e in man.get("entries", []) if all(k in e for k in ("id", "family", "tf"))],
        "timeframes": tfs, "virtual_balance_usdt": balance, "started_at": led["started_at"] if led else None,
        "config_hash": man.get("config_hash"),
        "errors": [f"manifest unreadable: {man['manifest_error']}"] if "manifest_error" in man else [],
        "events": (led or {}).get("events", [])[-10:],
    }
    cur_hash = _cfg_hash(root, exp_id)
    out["config_intact"] = bool(led) and cur_hash == led["config_hash"] == man.get("config_hash")
    if led and cur_hash != led["config_hash"]:
        out["errors"].append("configuration changed since start (results after the change belong to a new version)")
    fp = code_fingerprint(root)
    out["code_fingerprint"] = fp[:12]
    out["code_changed_since_start"] = bool(led) and fp != led["code_fingerprint"] and \
        fp not in {e.get("code_fingerprint") for e in led.get("events", []) if e.get("kind") == "code_update"}
    start = _dt(led["started_at"]) if led else None
    days = (now - start).total_seconds() / 86400 if start else 0.0
    out["days_elapsed"] = round(days, 2)
    out["days_remaining_to_minimum"] = round(max(0.0, float(led["min_days"]) - days), 2) if led else None
    trades_db = state / "tradesv3.sqlite"
    rows: list[dict[str, Any]] = []
    if trades_db.exists():
        try:
            with _ro(trades_db) as c:
                rows = [dict(r) for r in c.execute(
                    "SELECT id, pair, is_open, enter_tag, exit_reason, open_date, close_date, open_rate, open_rate_requested, "
                    "close_rate, close_rate_requested, amount, stake_amount, close_profit, close_profit_abs, fee_open_cost, "
                    "fee_close_cost FROM trades ORDER BY id")]
        except Exception as exc:
            out["errors"].append(f"trade DB unreadable: {type(exc).__name__}")
    else:
        out["errors"].append("no trade database yet")
    closed = [r for r in rows if not r["is_open"]]
    open_t = [r for r in rows if r["is_open"]]
    out.update(_trade_stats(closed, balance, mins))
    out["open_positions"] = [{k: t[k] for k in ("pair", "enter_tag", "open_date", "open_rate", "stake_amount")} for t in open_t]
    out["recent_trades"] = [{k: t[k] for k in ("pair", "enter_tag", "exit_reason", "open_date", "close_date", "close_profit",
                                                "close_profit_abs")} for t in closed[-20:]]
    out["execution_quality"] = _execution_quality(rows)
    in_pos = float(sum(t["stake_amount"] or 0.0 for t in open_t))
    reserved = round(balance * (1 - ratio), 8)
    out.update({"reserved_usdt": reserved, "in_positions_usdt": in_pos,
                "reserved_note": f"{(1 - ratio):.0%} of the virtual balance is held back by Freqtrade (tradable_balance_ratio "
                                 f"{ratio}) for fees/rounding. It is part of equity, not a loss.",
                "fees_usdt": out["fees_closed_usdt"] + float(sum(t["fee_open_cost"] or 0 for t in open_t))})
    risk_db = state / "risk_state.sqlite"
    out.update({"equity": None, "tradable_equity_usdt": None, "unrealized_usdt": None, "max_drawdown": None,
                "max_drawdown_sampled": None, "heartbeat_age_s": None, "halts": None,
                "kill_switch": (state / "KILL_SWITCH.json").exists(), "downtime_hours": None, "uptime_fraction": None,
                "outages": [], "regime": {}, "decision_coverage": None})
    eq: list[dict[str, Any]] = []
    decisions: list[tuple[str, str]] = []
    if risk_db.exists():
        try:
            with _ro(risk_db) as c:
                eq = [dict(r) for r in c.execute("SELECT ts, equity, unrealized, drawdown FROM equity ORDER BY ts")]
                kv = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM kv")}
                unparsed = 0
                for r in c.execute("SELECT pair, details FROM decisions WHERE stage = 'decision' ORDER BY id"):
                    try:
                        d = json.loads(r["details"]).get("decision") or {}
                    except (TypeError, ValueError):
                        unparsed += 1
                        d = {}
                    decisions.append((r["pair"], d.get("candle")))
                    out["regime"][r["pair"]] = d.get("regime", out["regime"].get(r["pair"]))
                if unparsed:
                    out["errors"].append(f"{unparsed} decision rows unreadable")
            hb = kv.get("heartbeat") or {}
            out["heartbeat_age_s"] = round((now - _dt(hb["ts"])).total_seconds()) if hb.get("ts") else None  # type: ignore[operator]
            out["halts"] = sorted(kv.get("halts") or {})
            out["process_blocks"] = hb.get("process_blocks")
            if start:
                eq = [r for r in eq if _dt(r["ts"]) >= start]  # type: ignore[operator]
                ts = [start] + [_dt(r["ts"]) for r in eq] + [now]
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
    realized = out["realized_usdt"]
    unreal = float(eq[-1]["unrealized"]) if eq else 0.0
    out["unrealized_usdt"] = unreal
    out["equity"] = balance + realized + unreal  # TOTAL equity, including the reserve
    out["total_equity_usdt"] = out["equity"]
    out["tradable_equity_usdt"] = float(eq[-1]["equity"]) if eq else balance * ratio  # risk-engine basis
    out["available_usdt"] = max(0.0, balance + realized - in_pos - reserved)
    out["net_pnl_usdt"] = realized + unreal
    out["net_return"] = (realized + unreal) / balance
    if eq:
        total = np.array([float(r["equity"]) + reserved for r in eq])
        out["max_drawdown"] = float(np.max(1 - total / np.maximum.accumulate(total)))
        out["max_drawdown_sampled"] = out["max_drawdown"]
        days_s: dict[str, float] = {}
        for r, v in zip(eq, total, strict=True):
            days_s[str(r["ts"])[:10]] = float(v)
        dvals = np.array(list(days_s.values()))
        dr = np.diff(dvals) / dvals[:-1] if len(dvals) > 1 else np.array([])
        sh = float(dr.mean() / dr.std(ddof=1) * np.sqrt(365)) if len(dr) > 2 and dr.std(ddof=1) > 0 else None
        _gate(out, "daily_sharpe_annualized", sh, len(dr), mins["daily_sharpe_min_days"], "daily observations")
        if out.get("daily_sharpe_annualized") is not None and out["closed_trades"] < mins["daily_sharpe_min_closed_trades"]:
            out["daily_sharpe_annualized"] = None
            out.setdefault("unavailable", {})["daily_sharpe_annualized"] = (
                f"needs >= {mins['daily_sharpe_min_closed_trades']} closed trades (has {out['closed_trades']})")
    else:
        out["daily_sharpe_annualized"] = None
        out.setdefault("unavailable", {})["daily_sharpe_annualized"] = "no equity samples yet"
    if start:
        iv = []
        for t in rows:
            o, cl = _dt(t["open_date"]), _dt(t["close_date"]) or now
            if o is not None:
                iv.append((max(o, start), min(cl, now)))
        span_s = (now - start).total_seconds()
        out["exposure_fraction"] = round(_union_seconds([x for x in iv if x[1] > x[0]]) / span_s, 4) if span_s > 0 else None
    else:
        out["exposure_fraction"] = None
    cov = _coverage(decisions, _base_tf_seconds(root), sorted({p for p, _ in decisions}) or ["BTC/USDT", "ETH/USDT"],
                    start, now)
    out.update(cov)
    hb_age = out["heartbeat_age_s"]
    out["status"] = ("not_started" if not led else "halted" if out["halts"] or out["kill_switch"]
                     else "stale" if hb_age is None or hb_age > 600 else "running")
    out["confirmatory_trades"] = P.confirmatory_trades(proto, exp_id)
    sch = P.schedule(start, out["closed_trades"], now, proto, exp_id)
    out["checkpoints"] = sch["checkpoints"]
    out["next_checkpoint"] = sch["next"]
    vs = P.validation_status(out, P.read_log(root))
    out["validation_status"] = vs["code"]
    out["verdict"] = vs["text"]
    est = _estimate(root, exp_id)
    if est:
        out["time_to_evidence"] = est
    return out


def _estimate(root: Path, exp_id: str) -> dict[str, Any] | None:
    try:
        return json.loads((root / "reports" / "research_v4" / "time_to_evidence.json").read_text())["experiments"].get(exp_id)
    except Exception:
        return None


def summary(root: Path, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    return {"generated_at": now.isoformat(timespec="seconds"), "evidence": EVIDENCE,
            "note": ("Experimental research accounts (simulated fills, 100 USDT virtual each). They do not count as "
                     "approved production validation and never promote a strategy automatically."),
            "protocol": "config/prospective_v4.json",
            "experiments": [account_status(root, e, now) for e in manifests(root)]}


def public(s: dict[str, Any]) -> dict[str, Any]:
    """Copy without private (underscore) keys - for API/report consumers."""
    return {**s, "experiments": [{k: v for k, v in e.items() if not k.startswith("_")} for e in s["experiments"]]}


def write_report(root: Path, now: datetime | None = None) -> dict[str, Any]:
    """reports/research_v3/forward_status.json (latest) + forward_daily.jsonl (one line per UTC day)."""
    full = summary(root, now)
    from trademind import prospective as P

    full["new_checkpoints"] = P.record_checkpoints(root, full["experiments"], now)
    s = public(full)
    out = root / "reports" / "research_v3" / "forward_status.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(s, indent=2, default=str) + "\n")
    day = s["generated_at"][:10]
    daily = out.with_name("forward_daily.jsonl")
    seen = {json.loads(line)["date"] for line in daily.read_text().splitlines() if line.strip()} if daily.exists() else set()
    if day not in seen:
        with daily.open("a") as f:
            f.write(json.dumps({"date": day, "experiments": {e["experiment_id"]: {
                k: e.get(k) for k in ("status", "days_elapsed", "closed_trades", "realized_usdt", "unrealized_usdt", "equity",
                                      "tradable_equity_usdt", "reserved_usdt", "fees_usdt", "win_rate", "profit_factor",
                                      "max_drawdown", "downtime_hours", "decision_coverage", "exposure_fraction")}
                for e in s["experiments"]}},
                default=str) + "\n")
    return full
