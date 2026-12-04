# TradeMind read-only monitoring API (v1)

Served by `trademind.api.app` (FastAPI), bound to `127.0.0.1:8090` by default. **Read-only**: there are
no endpoints that place, cancel or modify orders, change risk limits, toggle live mode or touch the
kill switch. Those actions exist only as local CLI commands.

Authentication: every endpoint except `GET /api/health` requires `Authorization: Bearer <TRADEMIND_API_TOKEN>`.
Missing/invalid token -> `401 {"detail": "..."}`. Comparison is constant-time.

All timestamps are ISO-8601 UTC strings. Monetary values are in the stake currency (USDT) as floats.
A value is `null` when it is genuinely unavailable (e.g. Freqtrade not running); the UI must show
"unavailable", never a made-up number.

Every response object includes `"mode": "paper" | "live"` at top level, or is a list wrapped as
`{"mode": ..., "items": [...]}`.

| Endpoint | Returns |
|---|---|
| `GET /api/health` (no auth) | `{"status": "ok", "mode"}` |
| `GET /api/overview` | `{"mode","generated_at","equity","starting_balance","net_pnl","realized_pnl","unrealized_pnl","fees_paid","drawdown","hwm","day_start_equity","daily_pnl","open_trades","closed_trades","sources":{"freqtrade_api":bool,"risk_db":bool},"errors":[str]}` |
| `GET /api/health/detail` | `{"mode","heartbeat":{"ts","age_seconds","open_trades","last_candle":{pair: ts}} or null,"freqtrade":{"reachable":bool,"state":str or null,"version":str or null},"risk_db":bool,"kill_switch":obj or null,"halts":{kind:{message,since,severity,requires_human}},"cooldown_until":str or null,"reconciled_at":str or null}` |
| `GET /api/risk` | `{"mode","kill_switch","halts","cooldown_until","reconciled_at","hwm","day","day_start_equity","limits":{...risk config...}}` |
| `GET /api/trades?limit=100` | `{"mode","items":[{"trade_id","pair","is_open","open_date","close_date","open_rate","close_rate","amount","stake_amount","profit_abs","profit_ratio","fees_abs","exit_reason","enter_tag"}]}` newest first |
| `GET /api/signals?limit=50` | `{"mode","items":[{"pair","candle_ts","prediction","threshold","do_predict","signal","model_ts","recorded_at","details":{}}]}` newest first |
| `GET /api/decisions?limit=100` | `{"mode","items":[{"id","ts","pair","stage","approved","reasons":[str],"details":{}}]}` newest first |
| `GET /api/events?limit=100` | `{"mode","items":[{"id","ts","severity":"info"/"warning"/"critical","kind","message","details":{}}]}` newest first |
| `GET /api/equity?limit=2000` | `{"mode","items":[{"ts","equity","realized","unrealized","fees","hwm","drawdown"}]}` oldest first |
| `GET /api/model` | `{"mode","pairs":{pair:{"approved_trained_ts","approved_at","age_hours","last_rejection_at","last_rejection_reasons","metrics"}},"history":[registry records, newest first]}` |
| `GET /api/logs?lines=200` | `{"mode","items":[str]}` (already redacted) |
