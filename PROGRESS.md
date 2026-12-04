# TradeMind AI V2 — persistent progress checklist

Single source of truth for what is done, running, pending or blocked. Updated as work proceeds so an
interrupted session can resume. Status: `[x]` done · `[~]` in progress/running · `[ ]` pending · `[!]` blocked (reason given).

Git baseline before V2: `98e86a6` (V1 state, no secrets).

## Phase 1 — finish and audit V1
- [ ] Extended data download (2017-08 → latest complete candle; 5m/15m/1h/4h/1d) + manifest
- [ ] Re-run full V1 development batch with current code (LightGBM, Random Forest, baselines)
- [ ] Doubled-cost stress, increased-slippage stress, dropped-fill stress, diagnostics (no-halt)
- [ ] Prove memory refactor is behaviour-neutral (trade-by-trade comparison vs pre-refactor run)
- [ ] Freqtrade lookahead-analysis + recursive-analysis + direct truncation test; explain every warning
- [ ] Source-code audit (targets, alignment, leakage, cache contamination, accounting, costs, risk bypass, duplicates, sizing, stops, restart, data) → reports/SECURITY_AUDIT.md + reports/AUDIT_FINDINGS in FINAL report
- [ ] Full test suite locally + in Docker
- [ ] Docker / dashboard / API / persistent risk controls verified
- [ ] V1 reports regenerated

## V2 research
- [ ] Pre-register V2 protocol (config/research_v2.json, docs/RESEARCH_PROTOCOL.md) BEFORE experiments
- [ ] Holdout status audit (is 2025-06-01 → latest untouched?)
- [ ] Research engine: data loader, causal features v2, causal regimes, strategy families A–E,G, conservative simulator, nested walk-forward, experiment log with checkpoints
- [ ] ML: predictive-signal study (horizons × timeframes × models), meta-labeling (LogReg/RF/LightGBM/XGBoost), calibration
- [ ] Statistics: block bootstrap, Holm correction, deflated Sharpe, per-regime/per-pair, account-size scenarios
- [ ] Run bounded experiments (budget in protocol); record every experiment incl. failures
- [ ] Gate each strategy PASS/FAIL/INCONCLUSIVE; freeze candidates; open holdout once only if a candidate passes development gates
- [ ] Stress tests (costs, slippage, latency, missed/partial fills, crashes)

## Production system
- [ ] Decision engine (BUY/SELL/HOLD/SUSPEND with audited reasons), approved-strategy registry (empty → HOLD)
- [ ] Champion–challenger: versioning, expiry, degradation monitor, rollback
- [ ] Scheduler service (data sync, reports, backups), heartbeat watchdog, resource limits
- [ ] Telegram: start/stop/fills/risk/model events + daily/weekly/monthly summaries
- [ ] Security: dependency scan, secret scan, API rate limiting, config validation
- [ ] Dashboard V2 (8 pages) + API endpoints
- [ ] Exchange integration verification (paths, reconciliation, client order IDs, testnet template)
- [ ] Paper infrastructure running in `tradebot`

## Documentation and reports
- [ ] docs/: ARCHITECTURE, INSTALLATION, STRATEGIES, AI_MODELS, RESEARCH_PROTOCOL, RISK_MANAGEMENT, SECURITY, PAPER_TRADING, LIVE_TRADING, LIVE_CHECKLIST, RUNBOOK, TROUBLESHOOTING, DEPLOYMENT
- [ ] reports/: STRATEGY_COMPARISON, FINAL_RESEARCH_REPORT, STRESS_TEST_REPORT, OVERFITTING_ANALYSIS, SECURITY_AUDIT, PROTOCOL_CHANGES, PAPER_TRADING_REPORT, LIVE_READINESS_REPORT, VALIDATION_GATE.json

## Log
- 2026-12-04 10:11 UTC — V2 started; baseline commit 98e86a6.
