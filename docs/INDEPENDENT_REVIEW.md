# Independent review package

For a qualified reviewer (quantitative finance, trading systems or security) asked to decide whether this system
could ever be trusted with real money. **Live requirement 14** needs a signed record in
`reports/INDEPENDENT_REVIEW.json` (`verdict`, `reviewer`, `code_fingerprint` = the current code). The live preflight
refuses without it, and the record is invalidated by any code change.

Nothing in this repository has been independently reviewed. Section 4 is the developer's own adversarial review. It
is a map of where to look hardest, **not** a substitute.

## 1. What to review, and where

| area | read first | then |
|---|---|---|
| architecture | `docs/ARCHITECTURE.md`, `README.md` | `docker-compose.yml`, `backend/trademind/` |
| research methodology | `docs/RESEARCH_PROTOCOL.md`, `config/research_v2.json`, `config/research_v3.json`, `reports/V3_RESEARCH_PROTOCOL.md` | `reports/PROTOCOL_CHANGES.md` (every post-registration change, incl. defects #8 and #11) |
| strategy source code | `backend/trademind/research/strategies_v2.py`, `backend/trademind/research_v3/strategies_v3.py` | production adapter `user_data/strategies/TradeMindV2Strategy.py`, `backend/trademind/ft/v2_frames.py`, `backend/trademind/decision.py` |
| historical data | `reports/data_manifest.json` (hashes, gaps, outages) | `scripts/data.py`; holdout boundary evidence in `reports/HOLDOUT_INTEGRITY.md` |
| experiment logs | `reports/research_v3/experiment_log.jsonl` (every V3 config evaluated), V2 caches under `user_data/research_cache` (local only, not in git) | `reports/research_v2/gates.json`, `reports/research_v3/results.json` |
| statistical analysis | `reports/V4_EVIDENCE_AUDIT.md` (Holm vs DSR counts, sensitivity, dominance, uncertainty) | `backend/trademind/research/stats_v2.py`, `backend/trademind/research/engine.py`, `backend/trademind/research_v3/engine_v3.py` |
| backtest execution assumptions | `reports/EXECUTION_PARITY_REPORT.md`, `reports/STRESS_TEST_REPORT.md` | `backend/trademind/research/simulator.py` (costs, slippage, stop handling), Freqtrade configs |
| forward evidence | `reports/PROSPECTIVE_VALIDATION_PROTOCOL.md`, `reports/EXPERIMENT_REGISTRY.json`, `reports/FORWARD_EXPERIMENTS.md` | `backend/trademind/experiments.py`, `backend/trademind/prospective.py`, ledger `reports/research_v3/forward_ledger.json` |
| risk management | `docs/RISK_MANAGEMENT.md`, `config/risk.example.json` | `backend/trademind/risk/{engine,sizing,config,killswitch}.py`, `tests/test_risk_engine.py` |
| exchange integration | `reports/EXECUTION_RELIABILITY.md`, `docs/EXCHANGE_RELIABILITY.md`, `docs/TESTNET_SETUP.md` | `backend/trademind/ft/{base_strategy,order_journal}.py`, `tests/test_order_reconciliation.py`, `scripts/testnet_check.py` |
| security controls | `docs/SECURITY.md`, `reports/SECURITY_AUDIT.md` | `backend/trademind/{redact,live_guard}.py`, `api/`, `scripts/security_check.py` |
| operations | `docs/RUNBOOK.md`, `docs/ALWAYS_ON_DEPLOYMENT.md`, `docs/BACKUP_AND_RECOVERY.md`, `reports/ops/OUTAGES.md` | `backend/trademind/{scheduler,ops,backup}.py` |
| live pathway | `docs/LIVE_TRADING.md`, `docs/LIVE_CHECKLIST.md`, `reports/VALIDATION_GATE.json` | `backend/trademind/live_guard.py`, `tests/test_live_guard.py` |
| known limitations | section 3 below; `reports/LIVE_READINESS_REPORT.md` | |

## 2. Reproduction

```bash
git clone <repository> && cd tradingbot
make setup                 # Docker image tradebot:local (Freqtrade 2026.11, Python 3.14); creates .env with random local secrets
make data                  # public OHLCV 2017-08 -> now; compare with reports/data_manifest.json hashes
make test                  # full suite in Docker (offline); make test-local for the .venv
make research              # V2 research (hours); outputs in reports/research_v2 + user_data/research_cache
PYTHONPATH=backend python scripts/research_v3.py research && ... gates   # V3 (needs the V2 cache)
PYTHONPATH=backend .venv/bin/python scripts/v4_evidence_audit.py          # re-derives Holm/DSR/parity figures
PYTHONPATH=backend .venv/bin/python scripts/v4_holdout_integrity.py       # holdout boundary evidence
make report                # regenerates every report from measured outputs + reports/VALIDATION_GATE.json
```
Bootstrap seeds are fixed in the protocol configs and code, so the research is deterministic given
the same data. Downloaded data after the original runs will differ in the most recent candles only. Development
periods end 2025-06-01, and the data hashes in the manifest let you confirm identical inputs. **Do not open the
locked holdout** (`make research-holdout`) unless the owner has authorized it for a frozen candidate.

## 3. Known limitations (stated, not hidden)

* **No strategy passed the development gates** (0/71 V2, 0/6 V3). The best candidate (BO_V3@4h) is INCONCLUSIVE:
  143 trades; corrected p 0.030 as computed, 0.0385 under the registered family (defect #11); the DSR fails; the top 5
  trades carry 54% of net profit.
* **Holdout:** rule-based families are sealed for performance but information-exposed (the price path through 2026-12 is
  known to the developer). The ML family is partially contaminated (the AI shadow trained inside the window).
  Prospective evidence must be the confirmatory evidence.
* **Forward evidence will take years:** about 2–6 trades a month; the confirmatory tests are about 6–8+ years away.
* **Exchange-side execution is unverified:** testnet not run (needs owner keys); the Freqtrade live order loop has never
  run against an exchange.
* **Single macOS host;** one 7 h 51 m outage already recorded; the host watchdog is optional and not installed.
* Research simulator vs Freqtrade: material differences for 5 of 6 V3 candidates (V4_EVIDENCE_AUDIT section c); the
  parity gate is one-sided.
* Two pairs (BTC/USDT, ETH/USDT), one exchange; results may not transfer.

## 4. Developer's adversarial self-review (NOT independent)

Questions the developer tried to break, with the honest answer. A reviewer should re-check each one.

| attack | answer / evidence | residual risk |
|---|---|---|
| Was the holdout used for selection? | No holdout trade, signal or score exists (253 trade caches, 42 Freqtrade exports, all timeranges end <= 2025-06-01; HOLDOUT_INTEGRITY.md) | the developer has seen the 2025-26 price path; V3 was designed after that |
| Is multiple testing under-counted? | Holm family as registered 77; **as applied 61** (defect #11); ML signal-study tests and V1 strategies are outside the family (sensitivity: m=113 gives BO_V3@4h p ≈ 0.056) | p = 0.030 is fragile; it is not evidence of profit |
| Could execution differences explain the edge? | BO_V3@4h: 143/143 entries matched, ratio 1.008; portfolios differ by which trades they take (audit section b) | Freqtrade backtests still simulate fills |
| Are costs realistic? | 0.15%/side backtest fee + slippage model; stress at 2x costs (STRESS_TEST_REPORT.md) | real slippage on small accounts unknown |
| Can a crash cause a duplicate buy? | create_order is never retried; the journal blocks entries while any order is uncertain; spot sells are bounded by holdings (EXECUTION_RELIABILITY.md) | journal not yet exercised inside a live Freqtrade process |
| Can an alert channel control the bot? | Telegram is send-only; Freqtrade's interactive bot is disabled (tested) | — |
| Can secrets leak? | env-value + pattern redaction (incl. `/bot<token>/` URLs, fixed in V4); `.env*` gitignored; history scanned before pushing | a public GitHub repository amplifies any future mistake |
| Can live start by accident? | live service only under a compose profile; preflight needs all 20 requirements PASS for the current code fingerprint, an independent review, compliance evidence, a passing testnet run and typed owner confirmation | — |
| Could experiment results be cherry-picked? | frozen hashes, an append-only ledger, a pre-registered single test per account, every code change logged | the owner could stop a losing experiment; stopping is logged and the result stays INCONCLUSIVE |

## 5. What must be independently verified before any real money

1. The statistical conclusions: the Holm/DSR implementation (incl. defect #11) and whether any forward result meets
   `reports/PROSPECTIVE_VALIDATION_PROTOCOL.md`.
2. Leakage and the holdout: re-run the truncation test and `scripts/v4_holdout_integrity.py`; judge whether the
   information exposure disqualifies a holdout evaluation.
3. The risk engine against the documented limits (sizing, daily loss, drawdown halt, cooldown, exposure caps).
4. The live order path: a testnet run, then a supervised minimal-capital live drill covering order placement, exchange
   stops, restart reconciliation and kill switch. This is a real-money step and needs owner authorization and all
   other requirements first.
5. Security: credential handling, API key permissions (trade-only, withdrawals disabled, IP-restricted), and that
   nothing is exposed beyond localhost.
6. Regulatory and exchange eligibility for the owner's jurisdiction (Pakistan; PVARA licensing status). A lawyer or
   compliance professional, not a software reviewer, should confirm this.

## 6. V6 additions for the reviewer

* **Cross-market replication** (owner-authorized, one-time): `config/cross_market_v6.json` was committed in a54bf77
  **before** any new-market data existed locally; eligibility was fixed in a5baff8 before scoring. Results:
  `reports/CROSS_MARKET_VALIDATION.md` / `CROSS_MARKET_RESULTS.json`, trades in `reports/research_v6/trades.csv`;
  reproduce with `scripts/v6_cross_market.py` (download → eligibility → research → report). **Verdict INCONCLUSIVE.**
  Please check:
  * the universe rule and the CoinMarketCap snapshot;
  * survivorship (XMR kept; BSV excluded by the 36-month rule);
  * the calendar-month block bootstrap;
  * the harness check (exact reproduction of the stored V3 statistics on BTC/ETH).
* **Binance spot testnet:** the failed original run is preserved next to the passing run. Root causes and fixes are in
  `reports/ORDER_EXECUTION_SAFETY_REVIEW.md` (V6). Please check:
  * that the passing checks require exchange codes (-1013, -2010), not exception names;
  * that the never-placed reconciliation ran on the real clock;
  * that cleanup touches only test-generated orders.
* **Still unverified by anyone:** Freqtrade's live order loop against a real exchange (no supported testnet mode).
* **Git history:** a full-history scan (V6) found no credential, environment file, database or key in any of the 20
  commits. The two pattern hits are fake tokens in test fixtures. The repository is public; local commits after
  `41dab24` are not pushed.
