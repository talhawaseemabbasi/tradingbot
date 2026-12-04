"""Read-only V2 dashboard endpoints (see docs/API_CONTRACT.md, "V2").

Every response carries `mode` and, where it reports performance, `evidence` ("paper" | "live" |
"backtest") so simulated results can never be mistaken for real-money results. Nothing is estimated
or filled in: unavailable values are null and the reason is listed in `errors`.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import Depends, FastAPI, Query

from trademind.redact import redact_obj
from trademind.risk.state import RiskStateStore, parse_iso


def _read_json(p: Path) -> Any:
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:
        return None


def _closed(trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [t for t in trades if not t.get("is_open") and t.get("close_date")]


def _stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    pnl = np.array([t.get("profit_abs") or 0.0 for t in trades], dtype=float)
    if not len(pnl):
        return {"trades": 0, "win_rate": None, "profit_factor": None, "avg_win": None, "avg_loss": None,
                "expectancy": None, "net": 0.0, "fees": 0.0}
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    fees = float(sum((t.get("fee_open_cost") or 0) + (t.get("fee_close_cost") or 0) for t in trades))
    return {"trades": int(len(pnl)), "win_rate": float(len(wins) / len(pnl)),
            "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
            "avg_win": float(wins.mean()) if len(wins) else None, "avg_loss": float(losses.mean()) if len(losses) else None,
            "expectancy": float(pnl.mean()), "net": float(pnl.sum()), "fees": fees}


def register_v2(app: FastAPI, settings: Any, ft: Any, store: Callable[[], RiskStateStore | None],
                auth: Any, ft_try: Callable[..., Any]) -> None:
    root = settings.state_dir.parents[2] if len(settings.state_dir.parents) > 2 else Path.cwd()
    evidence = "live" if settings.mode == "live" else "paper"
    dep = [Depends(auth)]

    def trades_all(errors: list[str]) -> list[dict[str, Any]]:
        data = ft_try("trades", errors, limit=500)
        return list((data or {}).get("trades", []))

    @app.get("/api/v2/performance", dependencies=dep)
    def performance() -> dict[str, Any]:
        errors: list[str] = []
        trades = trades_all(errors)
        closed = _closed(trades)
        now = datetime.now(UTC)
        periods = {}
        for name, days in (("daily", 1), ("weekly", 7), ("monthly", 30)):
            cut = now - timedelta(days=days)
            sel = [t for t in closed if parse_iso(str(t["close_date"]).replace(" ", "T")) >= cut]
            periods[name] = _stats(sel)
        by_strategy: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_pair: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for t in closed:
            by_strategy[t.get("enter_tag") or "untagged"].append(t)
            by_pair[t.get("pair") or "?"].append(t)
        equity, drawdown = [], []
        s = store()
        if s is not None:
            try:
                for r in s.query("SELECT ts, equity, drawdown FROM equity ORDER BY ts DESC LIMIT ?", (5000,))[::-1]:
                    equity.append({"ts": r["ts"], "equity": r["equity"]})
                    drawdown.append({"ts": r["ts"], "drawdown": r["drawdown"]})
            finally:
                s.close()
        return {"mode": settings.mode, "evidence": evidence, "overall": _stats(closed), "periods": periods,
                "by_strategy": {k: _stats(v) for k, v in by_strategy.items()},
                "by_pair": {k: _stats(v) for k, v in by_pair.items()},
                "equity": equity, "drawdown": drawdown, "errors": errors}

    @app.get("/api/v2/scanner", dependencies=dep)
    def scanner() -> dict[str, Any]:
        s = store()
        items: dict[str, Any] = {}
        if s is not None:
            try:
                rows = s.query("SELECT * FROM signals ORDER BY candle_ts DESC LIMIT ?", (200,))
            finally:
                s.close()
            for r in rows:
                if r["pair"] in items:
                    continue
                det = json.loads(r["details"] or "{}")
                items[r["pair"]] = {"pair": r["pair"], "candle_ts": r["candle_ts"], "recorded_at": r["recorded_at"],
                                    "decision": det.get("decision") or ("BUY" if r["signal"] else "HOLD"),
                                    "regime": det.get("regime"), "strategy": det.get("strategy"),
                                    "reasons": det.get("reasons", []), "shadow_entries": det.get("shadow_entries", []),
                                    "prediction": r["prediction"], "prediction_uncertainty": None}
        errors: list[str] = []
        for pair in list(items):
            c = ft_try("pair_candles", errors, pair=pair, timeframe="15m", limit=1)
            try:
                cols, row = c["columns"], c["data"][-1]
                items[pair]["last_close"] = row[cols.index("close")]
            except Exception:
                items[pair]["last_close"] = None
        return {"mode": settings.mode, "items": list(items.values()), "errors": errors}

    @app.get("/api/v2/positions", dependencies=dep)
    def positions() -> dict[str, Any]:
        errors: list[str] = []
        status = ft_try("status", errors)
        out = []
        for t in status or []:
            orders = t.get("orders") or []
            out.append({"trade_id": t.get("trade_id"), "pair": t.get("pair"), "strategy": t.get("enter_tag"),
                        "open_date": t.get("open_date"), "open_rate": t.get("open_rate"), "amount": t.get("amount"),
                        "stake_amount": t.get("stake_amount"), "current_rate": t.get("current_rate"),
                        "unrealized_pnl": t.get("total_profit_abs", t.get("profit_abs")),
                        "stop_loss": t.get("stop_loss_abs"), "take_profit": None,
                        "fees": (t.get("fee_open_cost") or 0) + (t.get("fee_close_cost") or 0),
                        "pending_orders": [{"side": o.get("ft_order_side"), "type": o.get("order_type"),
                                            "status": o.get("status"), "amount": o.get("amount"),
                                            "filled": o.get("filled"), "price": o.get("safe_price") or o.get("price")}
                                           for o in orders if o.get("is_open")]})
        return {"mode": settings.mode, "evidence": evidence, "items": redact_obj(out), "errors": errors}

    @app.get("/api/v2/risk", dependencies=dep)
    def risk_v2() -> dict[str, Any]:
        lim = _read_json(settings.risk_config_path) or {}
        s = store()
        kv: dict[str, Any] = {}
        intents = []
        if s is not None:
            try:
                kv = s.all_kv()
                intents = s.query("SELECT pair, risk_amount, approved_stake, status FROM intents "
                                  "WHERE status IN ('submitted','filled','unresolved') ORDER BY created_at DESC LIMIT ?", (50,))
            finally:
                s.close()
        errors: list[str] = []
        status = ft_try("status", errors) or []
        hb = kv.get("heartbeat") or {}
        eq = hb.get("equity")
        day_start, hwm = kv.get("day_start_equity"), kv.get("hwm")
        open_stake = float(sum((t.get("stake_amount") or 0) for t in status))
        open_pairs = {t.get("pair") for t in status}
        open_risk = float(sum(i["risk_amount"] for i in intents if i["status"] == "filled" and i["pair"] in open_pairs))
        closed = _closed(trades_all(errors))
        streak = 0
        for t in sorted(closed, key=lambda x: str(x["close_date"]), reverse=True):
            if (t.get("profit_abs") or 0) <= 0:
                streak += 1
            else:
                break

        def util(val: float | None, limit: float | None) -> float | None:
            return None if val is None or not limit else float(val / limit)
        daily_loss = max(0.0, (day_start - eq) / day_start) if eq and day_start else None
        dd = max(0.0, (hwm - eq) / hwm) if eq and hwm else None
        return {"mode": settings.mode, "kill_switch": (settings.state_dir / "KILL_SWITCH.json").exists(),
                "halts": kv.get("halts") or {}, "cooldown_until": kv.get("cooldown_until"),
                "daily_loss": daily_loss, "daily_loss_utilisation": util(daily_loss, lim.get("daily_loss_limit_frac")),
                "drawdown": dd, "drawdown_utilisation": util(dd, lim.get("max_drawdown_frac")),
                "exposure": (open_stake / eq) if eq else None, "open_risk": (open_risk / eq) if eq else None,
                "open_risk_utilisation": util((open_risk / eq) if eq else None, lim.get("max_open_risk_frac")),
                "consecutive_losses": streak, "consecutive_loss_limit": lim.get("consecutive_loss_limit"),
                "limits": {k: v for k, v in lim.items() if not k.startswith("_")}, "errors": errors}

    @app.get("/api/v2/models", dependencies=dep)
    def models() -> dict[str, Any]:
        reg = _read_json(root / "config" / "approved_strategies.json") or {}
        gates = _read_json(root / "reports" / "research_v2" / "gates.json") or {}
        sched = _read_json(root / "user_data" / "state" / "scheduler.json") or {}
        status = _read_json(settings.state_dir / "strategy_status.json") or {}
        hist = []
        # Paper bot identifier + the AI shadow bot (where FreqAI champion/challenger actually trains).
        for d in (settings.models_dir, settings.models_dir.parent / "trademind-ai-shadow-v1"):
            f = d / "trademind_registry.jsonl"
            if f.exists():
                hist += [{**json.loads(x), "source": d.name} for x in f.read_text().splitlines()[-100:] if x.strip()]
        hist.sort(key=lambda h: str(h.get("ts")))
        return redact_obj({"mode": settings.mode, "strategies": reg.get("strategies", []), "strategy_status": status,
                           "research_overall": gates.get("overall"), "research_generated_at": gates.get("generated_at"),
                           "freqai_candidates": list(reversed(hist)),
                           "promoted": sum(1 for h in hist if h.get("decision") == "promoted"),
                           "rejected": sum(1 for h in hist if h.get("decision") == "rejected"),
                           "last_training": hist[-1]["ts"] if hist else None,
                           "next_scheduled": (sched.get("next_runs") or {}), "evidence": "backtest+paper"})

    @app.get("/api/v2/system", dependencies=dep)
    def system() -> dict[str, Any]:
        errors: list[str] = []
        ping = ft_try("ping", errors)
        s = store()
        hb, events, reconciled = None, [], None
        if s is not None:
            try:
                hb = s.get("heartbeat")
                reconciled = s.get("reconciled_at")
                events = s.query("SELECT ts, severity, kind, message FROM events WHERE severity IN ('warning','critical') "
                                 "ORDER BY id DESC LIMIT ?", (25,))
            finally:
                s.close()
        now = datetime.now(UTC)
        manifest = _read_json(root / "reports" / "data_manifest.json") or {}
        freshness = {f"{f['pair']} {f['timeframe']}": {"last": f.get("last"), "stale_hours": (f.get("stale_seconds") or 0) / 3600}
                     for f in manifest.get("files", []) if f.get("present")}
        sched = _read_json(root / "user_data" / "state" / "scheduler.json") or {}
        return redact_obj({
            "mode": settings.mode,
            "workers": {"paper_bot": {"heartbeat": hb and hb.get("ts"),
                                      "age_seconds": (now - parse_iso(hb["ts"])).total_seconds() if hb else None},
                        "scheduler": {"heartbeat": sched.get("heartbeat"), "last_runs": sched.get("last_runs", {})}},
            "exchange_connectivity": {"freqtrade_api": bool(ping)},
            "data_freshness": freshness, "data_manifest_generated_at": manifest.get("generated_at"),
            "database": {"risk_db": s is not None}, "last_reconciliation": reconciled,
            "recent_errors": events, "docker": "see `docker compose ps` (containers cannot inspect the Docker daemon)",
            "errors": errors})

    @app.get("/api/v2/deployment", dependencies=dep)
    def deployment() -> dict[str, Any]:
        gate = _read_json(root / "reports" / "VALIDATION_GATE.json") or {}
        paper = _read_json(root / "reports" / "paper_evidence.json")
        sec = _read_json(root / "reports" / "security_status.json") or {}
        stress = _read_json(root / "reports" / "research_v2" / "stress.json")
        live_cfg = (root / "config.live.json").exists()
        return {"mode": settings.mode, "research": gate.get("research", {}), "verdicts": gate.get("verdicts", {}),
                "backtesting": {"status": gate.get("backtesting_status")}, "stress_testing": {"available": stress is not None},
                "security": sec, "paper": paper,
                "live_eligibility": gate.get("live_eligibility", "NOT ELIGIBLE"),
                "live_configured": live_cfg, "outstanding": gate.get("outstanding", []),
                "evidence_labels": {"research": "historical backtest", "paper": "prospective simulated fills",
                                    "testnet": "not run", "live": "none"}}

    @app.get("/api/v2/reports", dependencies=dep)
    def reports(limit: int = Query(30, ge=1, le=365)) -> dict[str, Any]:
        d = root / "reports" / "paper" / "summaries"
        items = []
        if d.exists():
            for p in sorted(d.glob("*.json"))[-limit:][::-1]:
                items.append(_read_json(p))
        return {"mode": settings.mode, "evidence": evidence, "items": items}
