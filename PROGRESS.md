# TradeMind AI — persistent progress checklist (V2 – V6)

Single source of truth for what is done, running, pending or blocked; updated as work proceeds so an interrupted
session can resume. `[x]` done · `[~]` running · `[ ]` pending · `[!]` blocked (reason given).

Commits: baseline `98e86a6` · V2 protocol pre-registered `d138e5d` · research engine `09d7586` · V2 systems `6d1bca3` · dashboard `39cd84f` · SQLite fix `78881b4` · final reports `f4cb82c` · tag `v2-final` · V3 protocol + stop fix `be20688` · V3 experiments/parity `7c759c6` · V3 complete `55e0324` · V4 pre-registration `4ed335e` · V4 ops `de40e27` · V4 complete `2b8ec10` · V5 safety fixes `0c72e90` · V5 `b271592` · V6 cross-market protocol `a54bf77` · eligibility `a5baff8` · results `be83e3b` · V6 `732b927`.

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
- [!] Exchange testnet run — needs owner-created testnet keys (not requested by design); checker ready (`make testnet-check`, docs/TESTNET_SETUP.md)

## V3 — profitability validation and real-money preparation
- [x] V3 baseline: V2 tagged `v2-final`; 877 tests + 51 frontend tests preserved
- [x] Protocol pre-registered BEFORE any V3 experiment (config/research_v3.json, `be20688`): cumulative Holm m=77, dual evaluation (research + Freqtrade), parity gate, bounded C3 grid (16/tf), 4 portfolios, DSR de-noising correction, stop rule, forward experiments
- [x] Failure diagnostics of the 4 promising V2 candidates → reports/V3_FAILURE_DIAGNOSTICS.md
- [x] Execution parity: found+fixed fee-biased stop placement (~30 bp too tight); after fix 99.2% entries matched, mean return within 1% → reports/EXECUTION_PARITY_REPORT.md
- [x] Forward experiments EXP_BO1H_v1, EXP_BO4H_v1, EXP_MOM4H_v1, EXP_ADAPT4H_v1 started 2026-12-04T19:10:29Z (separate Freqtrade dry-run bots, 100 USDT each, frozen hashes) → reports/FORWARD_EXPERIMENTS.md
- [~] Forward experiments: minimum 90 days (earliest evaluation 2027-03-04) and 30 closed trades each
- [x] V3 research, research-simulator side (BO_V3@1h/4h, PORT_EQ_RISK, PORT_4H, PORT_V3, PORT_EQ_RISK_RELMOM)
- [x] V3 research, Freqtrade production-path side (walk-forward replay via registry active windows)
- [x] Holdout boundary audit: all checks OK → reports/research_v3/holdout_audit.json (holdout NOT opened)
- [x] Exchange reliability: Freqtrade order-path audit + adversarial tests → docs/EXCHANGE_RELIABILITY.md; testnet checker + docs/TESTNET_SETUP.md
- [x] Automation: scheduler experiment watchdog/report jobs, backups of all accounts, `make daily`, `make experiments`
- [x] API `/api/v3/experiments`, `/api/v3/comparison`; dashboard Experiments page
- [x] AI policy: no new ML in V3; FreqAI stays in the isolated shadow bot (never trades)
- [x] V3 reports: V3_RESEARCH_PROTOCOL, V3_FAILURE_DIAGNOSTICS, EXECUTION_PARITY_REPORT, BREAKOUT_RESEARCH_REPORT, PORTFOLIO_RESEARCH_REPORT, FORWARD_EXPERIMENTS, VALIDATION_GATE.json (V3 section), LIVE_READINESS_REPORT (V3 update), README V3 block; `make report` now regenerates all of them
- [x] Full test suite after V3: 906 Python tests pass (local .venv and Docker), 80 frontend tests pass, ruff clean, security check PASS (0 secret findings)
- [!] Testnet execution run - needs owner-created Binance spot-testnet keys in `.env.testnet` (never pasted into chat); then `make testnet-check`
- [x] Real-money verdict after V3: NOT READY (live eligibility NOT ELIGIBLE; 6 of 20 requirements FAIL, 10 PENDING)

## V4 — autonomous operations, forward validation, real-money readiness
- [x] V3 stop rule respected: no historical optimisation, no new indicators/models, gates unchanged, holdout not opened (verified by git diff)
- [x] Experiment audit: EXP_BO4H_v1 runs the V2 C_breakout rule, not BO_V3@4h
- [x] EXP_BO4H_V3_v1 (BO_V3@4h last-block selection) pre-registered (`4ed335e`) and started 2026-12-04T20:12:46Z
- [x] Prospective protocol `config/prospective_v4.json`: one powered confirmatory test per account (alpha 0.01), futility looks, display minimums -> reports/PROSPECTIVE_VALIDATION_PROTOCOL.md, reports/EXPERIMENT_REGISTRY.json
- [x] Metrics: total vs tradable equity (1% reserve is not a loss), gated statistics with reasons, coverage, exposure, execution quality, regime; checkpoint log
- [x] Order journal + automatic reconciliation (live only); 24 adversarial tests; equivalence proven for dry-run -> reports/EXECUTION_RELIABILITY.md
- [x] Testnet checker hardened (isolated checks, cleanup, journal checks, keyless public check PASSED); live preflight requires a passing testnet run
- [!] Testnet run - needs owner-created testnet keys (`.env.testnet`), then `make testnet-check`
- [x] Ops: healthchecks on all services, outage auto-detection, missed-job catch-up, data backfill, integrity checks, verified backups of every account, weekly restore test, encrypted export, host watchdog (owner installs)
- [x] `make daily` covers containers/health/CPU/memory, experiments, data, integrity, backups, restore test, log errors, risk limits, live-lock evidence
- [x] Telegram: outbound-only, all requested events incl. SIMULATED trade alerts; `make telegram-test` (not configured yet)
- [x] Dashboard: per-account cards, evidence categories incl. exchange testnet, table-wrap fix (106 frontend tests)
- [x] Audits: reports/HOLDOUT_INTEGRITY.md (rule-based sealed but information-exposed; ML partially contaminated), reports/V4_EVIDENCE_AUDIT.md (Holm m defect #11, no status change)
- [x] Docs: TESTNET_SETUP, TELEGRAM_SETUP, ALWAYS_ON_DEPLOYMENT, BACKUP_AND_RECOVERY, INDEPENDENT_REVIEW; RUNBOOK (block vs stop vs emergency)
- [x] Verification: 946 Python tests (local + Docker), 106 frontend, ruff, compose, security PASS, experiments-verify OK
- [~] Forward experiments collecting evidence (day-90 review 2027-03-04; confirmatory tests years away)
- [x] Real-money verdict after V4: NOT READY (4 PASS / 6 FAIL / 10 PENDING; NOT ELIGIBLE) -> reports/V4_OPERATIONAL_READINESS.md

## V5 — practical validation and final operational review
- [x] Statistical power review (read-only): effective n ~87 of 143; MDE at 200 trades = historical Sharpe; shrinkage posterior SR 0.20; sequential/anytime-valid designs save ~20% only -> reports/STATISTICAL_POWER_REVIEW.md
- [x] Conclusion: NO forward-only validation shorter than several years is defensible -> reports/PRACTICAL_VALIDATION_REVIEW.md
- [ ] Owner decision: independent evidence proposal (cross-market replication of frozen BO_V3@4h; NOT executed) -> reports/INDEPENDENT_EVIDENCE_PROPOSAL.md
- [ ] Owner decision: prospective-v5.0 anytime-valid monitoring (only valid while accounts have 0 trades; NOT adopted)
- [x] Order execution safety review: 2 defects fixed (premature not_placed; protective-order cancellation) + lock + install guard; production path verified via Freqtrade's real Binance order code -> reports/ORDER_EXECUTION_SAFETY_REVIEW.md
- [x] Alerts labelled SIMULATED / REAL MONEY, ACTION REQUIRED / RISK WARNING
- [x] Experiments verified end to end (data, 100% candle coverage, signals, equity, hashes); no entry signal yet, so simulated fills not yet exercised forward
- [x] Equivalence: 5/5 experiment configs identical with old vs new code (reports/research_v5/equivalence_v5.json); code_update events logged
- [!] Mac on battery; on power it sleeps ~20 min after activity -> owner action (docs/OWNER_QUICKSTART.md)
- [x] Owner quickstart, testnet and Telegram guides (beginner level)
- [x] Verification: 959 Python tests (local + Docker), 106 frontend, ruff, compose, security PASS, experiments-verify OK, backups/restore/export OK
- [x] Verdict: NOT READY (4 PASS / 6 FAIL / 10 PENDING); engineering scope closed — remaining items are owner actions, decisions and time

## V6 — testnet, cross-market validation, operations
- [x] Testnet: root causes found with exchange evidence (A: PERCENT_PRICE_BY_SIDE, not NOTIONAL; B: ccxt local InvalidOrder on 0.00001 BTC fee-guess dust; C: simulated clock); fixed; original failed report preserved
- [x] Testnet rerun 2026-12-04 21:15–21:21 UTC: 11/11 PASS, cleanup clean, real-clock reconciliation (365 s), test exposure 0, open test orders 0
- [x] Live guard requires clean cleanup + real clock; journal treats a full order-history page as inconclusive
- [x] Cross-market protocol pre-registered (`a54bf77`) before data; eligibility fixed (`a5baff8`) before scoring; one research run + one Freqtrade run
- [x] Cross-market result: INCONCLUSIVE (649 trades on 8 assets, PF 1.80, p 0.050 > 0.01, top-5 = 66% of net; Freqtrade path halted by the 10% DD limit in 2022)
- [x] Deviation disclosed: Freqtrade downloader overshoot (unused, deleted; PROTOCOL_CHANGES #12)
- [x] Telegram secure setup (`make telegram-setup`), kill-switch/halt alerts, monthly experiment summary
- [ ] Owner: Telegram credentials (pending), macOS sleep + Docker autostart (pending), watchdog install (pending), off-device backup (pending)
- [x] Git history scan: no secrets/env/db files in any commit; nothing pushed
- [x] Verification: 970 Python tests (local + Docker), 106 frontend, ruff, compose, security PASS, experiments-verify OK, equivalence 5/5
- [x] Recommendation: stop active strategy research (pre-registered termination); keep the 5 paper experiments as passive monitoring; live NOT READY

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
- 2026-12-04 11:04 → 18:55 UTC — Docker Desktop stopped (outage ~7 h 51 m, recorded in reports/ops/OUTAGES.md).
- 19:00 — V3 protocol pre-registered (`be20688`) before any V3 experiment; stop-placement defect fixed.
- 19:10 — 4 forward experiment accounts started; main paper bots restarted with the stop fix.
- 19:19–19:28 — V3 research (research simulator + Freqtrade production path) run on development data only.
- 19:28 — PROTOCOL_CHANGES #8 (two implementation defects in V3 scoring fixed; no status changed). Result: NO_V3_CANDIDATE_PASSED_DEVELOPMENT; stop rule applies; holdout sealed (boundary audit OK).
- 19:33 — initial backups of paper, AI shadow and all 4 experiment DBs; `make daily` all bots OK.
- 19:36 — corrupt experiment manifests now stay visible to monitoring (watchdog alerts); 906 tests pass (local + Docker); reports regenerated.
- 2026-12-04 20:05 UTC — V4 started; EXP_BO4H_v1 found to run the V2 rule; BO_V3@4h frozen for a new account.
- 20:09 — V4 pre-registration committed (`4ed335e`) before EXP_BO4H_V3_v1 started; 0 forward trades in any account.
- 20:12 — maintenance restart (code_update events logged); EXP_BO4H_V3_v1 started (2-min startup crash-loop, logged).
- 20:20 — first comprehensive `make daily` found the AI-shadow signal-audit defect; fixed (`de40e27`), logged restart.
- 20:35 — audits complete: holdout information-exposed (ML partially contaminated); Holm m defect logged (#11).
- 20:45 — 946 Python + 106 frontend tests pass; reports regenerated; verdict NOT READY.
- 20:53 — V5: power review computed (read-only).
- 21:00 — V5 journal safety fixes committed (`0c72e90`); equivalence 5/5 identical; logged restart of all bots.
- 21:05 — V5 reports, owner quickstart; 959 + 106 tests pass; verdict NOT READY; nothing pushed to GitHub.
- 21:11 UTC — V6: testnet account reconciled read-only; root causes confirmed with two rejected diagnostic orders.
- 21:17 — cross-market protocol committed (`a54bf77`) before any new-market data; 21:20 eligibility committed (`a5baff8`).
- 21:21 — testnet 11/11 PASS on the real clock, cleanup clean.
- 21:23–21:30 — cross-market research + Freqtrade path run once: INCONCLUSIVE; overshoot deviation logged (#12).
- 21:35 — V6 committed (`732b927`); code_update events logged; bots restarted; 970 + 106 tests pass; nothing pushed.
