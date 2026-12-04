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

## V2 endpoints (dashboard control centre)

All require the bearer token and are GET-only. Performance responses carry `evidence` = `"paper"` | `"live"`
(the API never serves backtest numbers as account performance). `null` = unavailable; reasons in `errors`.

| Endpoint | Returns |
|---|---|
| `GET /api/v2/performance` | `{"mode","evidence","overall":Stats,"periods":{"daily":Stats,"weekly":Stats,"monthly":Stats},"by_strategy":{tag:Stats},"by_pair":{pair:Stats},"equity":[{"ts","equity"}],"drawdown":[{"ts","drawdown"}],"errors":[str]}` where `Stats = {"trades","win_rate","profit_factor","avg_win","avg_loss","expectancy","net","fees"}` (USDT; win_rate fraction) |
| `GET /api/v2/scanner` | `{"mode","items":[{"pair","candle_ts","recorded_at","decision":"BUY"/"SELL"/"HOLD"/"SUSPEND","regime","strategy","reasons":[str],"shadow_entries":[str],"prediction","prediction_uncertainty","last_close"}],"errors"}` |
| `GET /api/v2/positions` | `{"mode","evidence","items":[{"trade_id","pair","strategy","open_date","open_rate","amount","stake_amount","current_rate","unrealized_pnl","stop_loss","take_profit","fees","pending_orders":[{"side","type","status","amount","filled","price"}]}],"errors"}` |
| `GET /api/v2/risk` | `{"mode","kill_switch":bool,"halts":{},"cooldown_until","daily_loss","daily_loss_utilisation","drawdown","drawdown_utilisation","exposure","open_risk","open_risk_utilisation","consecutive_losses","consecutive_loss_limit","limits":{},"errors"}` (fractions; utilisation = value / limit) |
| `GET /api/v2/models` | `{"mode","strategies":[registry entries with id,family,tf,params,mode("paper"/"shadow")],"strategy_status":{},"research_overall","research_generated_at","freqai_candidates":[registry records],"promoted","rejected","last_training","next_scheduled":{job:ts},"evidence"}` |
| `GET /api/v2/system` | `{"mode","workers":{"paper_bot":{"heartbeat","age_seconds"},"scheduler":{"heartbeat","last_runs":{}}},"exchange_connectivity":{"freqtrade_api":bool},"data_freshness":{"PAIR TF":{"last","stale_hours"}},"data_manifest_generated_at","database":{"risk_db":bool},"last_reconciliation","recent_errors":[{"ts","severity","kind","message"}],"docker":str,"errors"}` |
| `GET /api/v2/deployment` | `{"mode","research":{},"verdicts":{name:"PASS"/"FAIL"/"INCONCLUSIVE"},"backtesting":{},"stress_testing":{},"security":{},"paper":{...}or null,"live_eligibility":str,"live_configured":bool,"outstanding":[str],"evidence_labels":{}}` |
| `GET /api/v2/reports?limit=30` | `{"mode","evidence","items":[summary objects: {"period","start","end","starting_balance","ending_balance","realized","unrealized","fees","trades","wins","losses","win_rate","profit_factor","max_drawdown","strategies","risk_status"}]}` |

Rate limit: `429` after `TRADEMIND_API_RATE_PER_MIN` (default 240) requests per client per minute.

## V3 endpoints (read-only, bearer token)

| Endpoint | Returns |
|---|---|
| `GET /api/v3/experiments` | Forward experiment accounts (`evidence: "experimental paper"`, `counts_as_production_validation: false`). Per account: status (`running`/`stale`/`halted`/`not_started`), frozen strategies, start time, days elapsed / remaining to the 90-day minimum, closed and open trades, win rate, profit factor, expectancy, realized P&L, equity, max drawdown, fees, downtime / uptime / outages, config integrity, verdict, errors. Undefined statistics are `null`. |
| `GET /api/v3/comparison` | One row per strategy, with separate evidence columns: `historical_backtest`, `locked_holdout`, `experimental_shadow`, `experimental_paper`, `approved_prospective_paper`, `real_money`. Each column is `{available: false, reason}` or its own metrics. Labels are in `labels`. Values are never mixed across columns and never estimated. |
