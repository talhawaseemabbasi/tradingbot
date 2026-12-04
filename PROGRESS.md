# TradeMind AI V2 — persistent progress checklist

Single source of truth for what is done, running, pending or blocked; updated as work proceeds so an interrupted
session can resume. `[x]` done · `[~]` running · `[ ]` pending · `[!]` blocked (reason given).

Commits: baseline `98e86a6` · V2 protocol pre-registered `d138e5d` · research engine `09d7586` · V2 systems `6d1bca3` · dashboard `39cd84f` · SQLite fix `78881b4` · final reports `f4cb82c`.

## Phase 1 — finish and audit V1
- [x] Extended data download 2017-08-17 → latest closed candle (5m/15m/1h/4h/1d), manifest OK (0 duplicates; outages flagged)
- [x] V1 development batch re-run with current code: LightGBM 39 tr −3.73%, Random Forest 11 tr −1.42%; stress (2× fee, slippage, dropped fills) and no-halt diagnostics complete
- [x] Behaviour equivalence of the memory refactor: IDENTICAL trades (39/39, same net)
- [x] Leakage: truncation test 0/9598 mismatches; EMA lookahead no bias; model flag limited to FreqAI target columns (proven harmless); recursive: no indicator lookahead
- [x] Source-code audit → reports/SECURITY_AUDIT.md (defects found and fixed are listed)
- [x] Cross-engine check: research simulator vs Freqtrade production engine (95% entries matched; production 27% lower returns)
- [x] Docker paper stack verified (tradebot healthy, reconciled, HOLD decisions logged; API 401/200; scheduler healthy)

## V2 research
- [x] Protocol pre-registered before experiments (config/research_v2.json, commit d138e5d)
- [x] Holdout audit: 2025-06-01 → latest never evaluated by any experiment → SEALED (no candidate qualified)
- [x] Engine: causal features/regimes, families A–E (+G on 4h/1d), conservative simulator, nested walk-forward, regime gating, adaptive portfolios
- [x] ML: signal study (32 cells), F1 direct (12), F2 meta-labelling (12), calibration, feature diagnostics
- [x] Statistics: block bootstrap, Holm (71 candidates), deflated Sharpe (263 trials), random-entry benchmarks
- [x] Result: 0 / 71 candidates passed development gates (40 FAIL, 31 INCONCLUSIVE)
- [x] Stress for top-3 candidates (costs, slippage, stop slippage, missed/partial fills, crash windows, 50–5000 USDT accounts)

## Production system
- [x] Decision engine + V2 strategy (approved registry empty → HOLD; 3 shadow strategies logged)
- [x] Champion/challenger FreqAI in AI shadow bot (never trades); backoff fix for live retry storm
- [x] Scheduler/watchdog, summaries, backups/restore, degradation monitor, resource limits, restart policies
- [x] Telegram send-only events (start, fills, risk, suspension, model promoted/rejected, connectivity, summaries)
- [x] Security: secret scan, hardening, pip-audit (0), npm audit (dev-only findings), rate limiting
- [x] Live guard: 20 requirements + independent review + code/risk/registry/gate fingerprints
- [x] Dashboard V2 (8 pages, 51 frontend tests) verified against the live API
- [!] Exchange testnet run — needs owner-created testnet keys (not requested by design)

## Documentation and reports
- [x] docs/: ARCHITECTURE, INSTALLATION, STRATEGIES, AI_MODELS, RESEARCH_PROTOCOL, RISK_MANAGEMENT, SECURITY, PAPER_TRADING, LIVE_TRADING, LIVE_CHECKLIST, RUNBOOK, TROUBLESHOOTING, DEPLOYMENT
- [x] reports regenerated after Phase 1 completes (FINAL_RESEARCH_REPORT, STRATEGY_COMPARISON, OVERFITTING_ANALYSIS, STRESS_TEST_REPORT, PAPER_TRADING_REPORT, LIVE_READINESS_REPORT, VALIDATION_GATE.json)

## Log
- 2026-12-04 10:11 UTC — V2 started; baseline commit 98e86a6.
- 10:30 — V2 protocol pre-registered and committed before any V2 experiment.
- 10:37 — V2 research complete: no candidate passed; holdout remains sealed.
- 10:42 — paper stack running in Docker (tradebot, ai-shadow, scheduler, api).
- 10:50 — kill-switch drill on live paper bot (SUSPEND verified); found+fixed SQLite host/VM boundary defect.
- 10:58 — Phase 1 complete; 877 tests pass locally and in Docker; final verdicts generated (real-money readiness FAIL).
