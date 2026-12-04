"""Read-only, token-authenticated monitoring API (see docs/API_CONTRACT.md).

It reads the risk-state DB (read-only), the model registry and the Freqtrade log, and proxies a
small whitelist of read-only Freqtrade REST endpoints server-side so the browser never holds
Freqtrade credentials. There are deliberately NO write endpoints.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from trademind.models.registry import ModelRegistry
from trademind.redact import redact_obj, redact_text
from trademind.risk import killswitch
from trademind.risk.state import RiskStateStore, parse_iso

logger = logging.getLogger(__name__)
MIN_TOKEN_LEN = 24


@dataclass
class ApiSettings:
    mode: str
    state_dir: Path
    models_dir: Path
    log_file: Path
    risk_config_path: Path
    api_token: str
    freqtrade_url: str = "http://127.0.0.1:8080"
    ft_username: str | None = None
    ft_password: str | None = None
    static_dir: Path | None = None

    @classmethod
    def from_env(cls, root: Path | None = None) -> ApiSettings:
        root = root or Path(os.environ.get("TRADEMIND_ROOT", Path.cwd()))
        mode = os.environ.get("TRADEMIND_MODE", "paper")
        if mode not in ("paper", "live"):
            raise RuntimeError("TRADEMIND_MODE must be paper or live")
        cfg_file = root / ("config.paper.json" if mode == "paper" else "config.live.json")
        cfg = json.loads(cfg_file.read_text()) if cfg_file.exists() else {}
        tm = cfg.get("trademind", {})
        identifier = (cfg.get("freqai") or {}).get("identifier", f"trademind-{mode}-v1")
        return cls(
            mode=mode,
            state_dir=root / tm.get("state_dir", f"user_data/state/{mode}"),
            models_dir=root / "user_data" / "models" / identifier,
            log_file=root / "user_data" / "logs" / mode / "freqtrade.log",
            risk_config_path=root / tm.get("risk_config", "config/risk.example.json"),
            api_token=os.environ.get("TRADEMIND_API_TOKEN", ""),
            freqtrade_url=os.environ.get("TRADEMIND_FREQTRADE_URL", "http://127.0.0.1:8080"),
            ft_username=os.environ.get("FREQTRADE__API_SERVER__USERNAME"),
            ft_password=os.environ.get("FREQTRADE__API_SERVER__PASSWORD"),
            static_dir=root / "frontend" / "dist",
        )


class FreqtradeClient:
    """Whitelisted GET-only client for the local Freqtrade REST API."""

    ALLOWED = {"ping", "version", "show_config", "profit", "status", "trades", "balance", "pair_candles"}

    def __init__(self, base: str, user: str | None, password: str | None, timeout: float = 5.0) -> None:
        self.base = base.rstrip("/")
        self.auth = (user, password) if user and password else None
        self.timeout = timeout

    def get(self, endpoint: str, **params: Any) -> Any:
        if endpoint not in self.ALLOWED:
            raise ValueError(f"endpoint {endpoint} not whitelisted")
        r = requests.get(f"{self.base}/api/v1/{endpoint}", params=params, auth=self.auth, timeout=self.timeout)
        r.raise_for_status()
        return r.json()


def create_app(settings: ApiSettings) -> FastAPI:
    if len(settings.api_token) < MIN_TOKEN_LEN:
        raise RuntimeError(
            f"TRADEMIND_API_TOKEN must be set and at least {MIN_TOKEN_LEN} characters (run make setup)"
        )
    app = FastAPI(title="TradeMind monitoring API (read-only)", docs_url=None, redoc_url=None, openapi_url=None)
    ft = FreqtradeClient(settings.freqtrade_url, settings.ft_username, settings.ft_password)
    token_bytes = settings.api_token.encode()

    def require_token(authorization: str | None = Header(default=None)) -> None:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="missing bearer token")
        supplied = authorization.removeprefix("Bearer ").strip().encode()
        if not hmac.compare_digest(supplied, token_bytes):
            raise HTTPException(status_code=401, detail="invalid token")

    def store() -> RiskStateStore | None:
        db = settings.state_dir / "risk_state.sqlite"
        if not db.exists():
            return None
        return RiskStateStore(db, read_only=True)

    def wrap(items: list[Any]) -> dict[str, Any]:
        return {"mode": settings.mode, "items": redact_obj(items)}

    def ft_try(endpoint: str, errors: list[str], **params: Any) -> Any:
        try:
            return ft.get(endpoint, **params)
        except Exception as exc:
            errors.append(f"freqtrade {endpoint}: {redact_text(type(exc).__name__)}")
            return None

    buckets: dict[str, list[float]] = {}
    rate_limit = int(os.environ.get("TRADEMIND_API_RATE_PER_MIN", "240"))

    @app.middleware("http")
    async def security_headers(request: Any, call_next: Any) -> Any:
        # Simple per-client sliding-window rate limit (localhost API; defence against runaway clients).
        import time as _t

        client = request.client.host if request.client else "unknown"
        now_s = _t.monotonic()
        win = [x for x in buckets.get(client, []) if now_s - x < 60.0]
        if len(win) >= rate_limit:
            return JSONResponse(status_code=429, content={"detail": "rate limit exceeded"})
        win.append(now_s)
        buckets[client] = win
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "mode": settings.mode}

    auth = [Depends(require_token)]

    @app.get("/api/health/detail", dependencies=auth)
    def health_detail() -> dict[str, Any]:
        s = store()
        errors: list[str] = []
        ping = ft_try("ping", errors)
        cfg = ft_try("show_config", errors) if ping else None
        ver = ft_try("version", errors) if ping else None
        out: dict[str, Any] = {
            "mode": settings.mode,
            "heartbeat": None,
            "freqtrade": {"reachable": bool(ping), "state": (cfg or {}).get("state"),
                          "version": (ver or {}).get("version")},
            "risk_db": s is not None,
            "kill_switch": killswitch.read(settings.state_dir),
            "halts": {},
            "cooldown_until": None,
            "reconciled_at": None,
            "errors": errors,
        }
        if s is not None:
            try:
                hb = s.get("heartbeat")
                if hb:
                    hb["age_seconds"] = (datetime.now(UTC) - parse_iso(hb["ts"])).total_seconds()
                out["heartbeat"] = hb
                out["halts"] = s.get("halts", {}) or {}
                cd = s.get("cooldown_until")
                out["cooldown_until"] = cd if cd and parse_iso(cd) > datetime.now(UTC) else None
                out["reconciled_at"] = s.get("reconciled_at")
            finally:
                s.close()
        return redact_obj(out)

    @app.get("/api/overview", dependencies=auth)
    def overview() -> dict[str, Any]:
        errors: list[str] = []
        s = store()
        profit = ft_try("profit", errors)
        status = ft_try("status", errors)
        balance = ft_try("balance", errors)
        trades = ft_try("trades", errors, limit=500)
        realized = (profit or {}).get("profit_closed_coin")
        unrealized = None
        if isinstance(status, list):
            unrealized = float(sum((t.get("total_profit_abs", t.get("profit_abs")) or 0.0) for t in status))
        starting = (balance or {}).get("starting_capital")
        equity = None
        if starting is not None and realized is not None and unrealized is not None:
            equity = float(starting) + float(realized) + unrealized
        fees = None
        if trades and isinstance(trades.get("trades"), list):
            fees = float(sum((t.get("fee_open_cost") or 0.0) + (t.get("fee_close_cost") or 0.0)
                             for t in trades["trades"]))
        hwm = day_start = None
        if s is not None:
            try:
                hwm = s.get("hwm")
                day_start = s.get("day_start_equity")
            finally:
                s.close()
        if equity is not None and hwm is not None:
            hwm = max(float(hwm), equity)
        drawdown = (hwm - equity) / hwm if (equity is not None and hwm) else None
        return {
            "mode": settings.mode,
            "generated_at": datetime.now(UTC).isoformat(),
            "equity": equity,
            "starting_balance": starting,
            "net_pnl": (equity - float(starting)) if equity is not None and starting is not None else None,
            "realized_pnl": realized,
            "unrealized_pnl": unrealized,
            "fees_paid": fees,
            "drawdown": drawdown,
            "hwm": hwm,
            "day_start_equity": day_start,
            "daily_pnl": (equity - float(day_start)) if equity is not None and day_start is not None else None,
            "open_trades": len(status) if isinstance(status, list) else None,
            "closed_trades": (profit or {}).get("closed_trade_count"),
            "sources": {"freqtrade_api": profit is not None, "risk_db": s is not None},
            "errors": errors,
        }

    @app.get("/api/risk", dependencies=auth)
    def risk() -> dict[str, Any]:
        out: dict[str, Any] = {"mode": settings.mode, "kill_switch": killswitch.read(settings.state_dir),
                               "halts": {}, "cooldown_until": None, "reconciled_at": None, "hwm": None,
                               "day": None, "day_start_equity": None, "limits": None}
        try:
            raw = json.loads(settings.risk_config_path.read_text())
            out["limits"] = {k: v for k, v in raw.items() if not k.startswith("_")}
        except Exception as exc:
            out["limits_error"] = type(exc).__name__
        s = store()
        if s is not None:
            try:
                kv = s.all_kv()
                out.update({k: kv.get(k) for k in ("halts", "cooldown_until", "reconciled_at", "hwm", "day",
                                                    "day_start_equity")})
                out["halts"] = out["halts"] or {}
            finally:
                s.close()
        return redact_obj(out)

    @app.get("/api/trades", dependencies=auth)
    def trades(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
        errors: list[str] = []
        data = ft_try("trades", errors, limit=limit)
        if data is None:
            return JSONResponse(status_code=503, content={"mode": settings.mode, "items": [], "errors": errors})  # type: ignore[return-value]
        items = []
        for t in sorted(data.get("trades", []), key=lambda x: x.get("trade_id", 0), reverse=True):
            items.append({
                "trade_id": t.get("trade_id"), "pair": t.get("pair"), "is_open": t.get("is_open"),
                "open_date": t.get("open_date"), "close_date": t.get("close_date"),
                "open_rate": t.get("open_rate"), "close_rate": t.get("close_rate"),
                "amount": t.get("amount"), "stake_amount": t.get("stake_amount"),
                "profit_abs": t.get("profit_abs") if not t.get("is_open") else t.get("total_profit_abs"),
                "profit_ratio": t.get("profit_ratio"),
                "fees_abs": (t.get("fee_open_cost") or 0.0) + (t.get("fee_close_cost") or 0.0),
                "exit_reason": t.get("exit_reason"), "enter_tag": t.get("enter_tag"),
            })
        return wrap(items)

    def _rows(sql: str, limit: int, json_cols: tuple[str, ...]) -> list[dict[str, Any]]:
        s = store()
        if s is None:
            return []
        try:
            rows = s.query(sql, (limit,))
        finally:
            s.close()
        for r in rows:
            for c in json_cols:
                try:
                    r[c] = json.loads(r[c]) if r.get(c) else ({} if c != "reasons" else [])
                except json.JSONDecodeError:
                    pass
        return rows

    @app.get("/api/signals", dependencies=auth)
    def signals(limit: int = Query(50, ge=1, le=1000)) -> dict[str, Any]:
        rows = _rows("SELECT * FROM signals ORDER BY candle_ts DESC LIMIT ?", limit, ("details",))
        for r in rows:
            r["signal"] = bool(r["signal"])
        return wrap(rows)

    @app.get("/api/decisions", dependencies=auth)
    def decisions(limit: int = Query(100, ge=1, le=2000)) -> dict[str, Any]:
        rows = _rows("SELECT * FROM decisions ORDER BY id DESC LIMIT ?", limit, ("reasons", "details"))
        for r in rows:
            r["approved"] = bool(r["approved"])
        return wrap(rows)

    @app.get("/api/events", dependencies=auth)
    def events(limit: int = Query(100, ge=1, le=2000)) -> dict[str, Any]:
        return wrap(_rows("SELECT * FROM events ORDER BY id DESC LIMIT ?", limit, ("details",)))

    @app.get("/api/equity", dependencies=auth)
    def equity(limit: int = Query(2000, ge=1, le=20000)) -> dict[str, Any]:
        rows = _rows("SELECT * FROM equity ORDER BY ts DESC LIMIT ?", limit, ())
        return wrap(list(reversed(rows)))

    @app.get("/api/model", dependencies=auth)
    def model() -> dict[str, Any]:
        if not settings.models_dir.exists():
            return {"mode": settings.mode, "pairs": {}, "history": []}
        reg = ModelRegistry.__new__(ModelRegistry)  # do not create directories from a read-only API
        reg.root = settings.models_dir
        reg.log_path = settings.models_dir / "trademind_registry.jsonl"
        reg.state_path = settings.models_dir / "trademind_promotion_state.json"
        pairs = {}
        now = datetime.now(UTC)
        for pair, st in reg.state().items():
            ts = st.get("approved_trained_ts")
            age = (now.timestamp() - float(ts)) / 3600 if ts else None
            pairs[pair] = {**st, "age_hours": age}
        return redact_obj({"mode": settings.mode, "pairs": pairs, "history": list(reversed(reg.history(200)))})

    @app.get("/api/logs", dependencies=auth)
    def logs(lines: int = Query(200, ge=1, le=2000)) -> dict[str, Any]:
        if not settings.log_file.exists():
            return wrap([])
        with settings.log_file.open("r", errors="replace") as fh:
            tail = deque(fh, maxlen=lines)
        return wrap([redact_text(x.rstrip("\n")) for x in tail])

    from trademind.api.v2 import register_v2

    register_v2(app, settings, ft, store, require_token, ft_try)
    from trademind.api.v3 import register_v3

    register_v3(app, settings, require_token)

    if settings.static_dir and settings.static_dir.exists():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="dashboard")

    return app
