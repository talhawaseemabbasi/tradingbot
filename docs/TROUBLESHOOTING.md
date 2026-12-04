# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `make paper` fails: `.env` missing | Run `make setup`. |
| Freqtrade: `'' is too short` (jwt_secret_key) | `.env` not loaded. Use the Make targets (Compose reads `.env`). For native runs, `set -a; source .env`. |
| Dashboard shows "unavailable" everywhere | `tradebot` not running or still starting (`docker compose ps`, `make logs`). The API never invents numbers. |
| Dashboard 401 | Wrong token: paste `TRADEMIND_API_TOKEN` from `.env`. |
| No trades in paper | Expected unless a strategy is approved (see docs/PAPER_TRADING.md). Decisions show HOLD with reasons. |
| `SUSPEND` decisions | A risk block: `make status` lists halts, kill switch, stale data, unreconciled state. |
| `halt:max_drawdown` | Needs human review: `make risk-reset KIND=max_drawdown` (interactive). |
| Container exits immediately | `docker compose logs tradebot`. Config/schema errors are printed. |
| OOM-killed research (exit −9) | Give Docker ≥ 8 GB. Research uses float32 features. Avoid running heavy jobs in parallel. |
| `bind source path does not exist: config.live.json` | Expected: live is not configured (fail-closed). |
| Linux permission denied on `user_data` | `sudo chown -R 1000:1000 user_data reports`. |
| Exchange API errors / geo-blocking | The public data source may be unavailable in your region. Switch `exchange.name` to an exchange you are authorised to use, then re-run `make data` and the research (results differ per venue). |
| Scheduler unhealthy | `docker compose logs tradebot-scheduler`. Check `user_data/state/scheduler.json`. |
| Restore needed | `make stop` → `make restore BACKUP=user_data/backups/paper/<ts>` → `make paper`. The bot reconciles before entries. |
