# TradeMind AI — Phased Implementation Plan

This plan was written before implementation began and is kept as a record. Status markers are
updated at handoff; see the README "Status" section for the authoritative current state.

| Phase | Goal | Exit criterion |
|---|---|---|
| 0. Setup | Pinned Python env (Freqtrade + FreqAI + LightGBM), repo skeleton, Docker Compose, Makefile/CLI | `make setup` and `make test` succeed on a clean checkout |
| 1. Data | Download public OHLCV through Freqtrade/CCXT; independent quality checks (duplicates, gaps, UTC alignment, incomplete/stale candles, OHLC sanity); reproducible manifest | `make data` writes `reports/data_manifest.json` with coverage + hashes |
| 2. Baselines | Cash, buy-and-hold, seeded random, EMA trend baseline sharing the same risk gate, sizing and exits | Baseline backtests run on identical dates/capital |
| 3. AI model | FreqAI LightGBM regressor (Random Forest comparison) predicting the log return from next-candle open to close 4 candles ahead; causal 15m/1h/4h features; purged chronological splits; per-retrain candidate gate vs naive + incumbent; model registry | Walk-forward backtest runs; leakage/causality tests pass |
| 4. Risk | Deterministic, fail-closed risk engine on the real entry path (`confirm_trade_entry` + approval registry so force entries without approval are rejected); sizing, exposure, daily loss, drawdown, cooldown, staleness, kill switch, persisted state, restart reconciliation | Unit + integration tests for each control |
| 5. Validation | Research protocol with preregistered gates, locked holdout, cost stress, missed-fill stress, regime breakdown, block-bootstrap uncertainty, lookahead/recursive analysis | `make validate` writes a gate report; failing => paper-only |
| 6. Paper | One-command paper trading (dry-run), heartbeat, audit log, read-only notifications | `make paper` starts; `make status` / `make kill` work |
| 7. Dashboard | Read-only authenticated API (localhost) + React/TS/Tailwind dashboard showing only real data | `npm run build` passes; API auth tests pass |
| 8. Live gating | Separate live config, interactive local activation, evidence checks, capital cap, compliance record, single-use activation token, runbook, review checklist | Tests prove live cannot start by default / without gate / via force entry / after risk shutdown |

Non-goals: futures, margin, leverage, shorting, martingale/DCA, paid APIs, automated live activation,
automatic capital scaling, any claim of profitability.
