# Live-readiness report

Generated 2026-12-04T21:32 UTC · git `unknown` · code fingerprint `2a85f334ed656f10…`

## Verdicts

| Area | Verdict |
|---|---|
| software correctness | **PASS** |
| research validity | **PASS** |
| profitability evidence | **FAIL** |
| risk management | **PASS** |
| security | **PASS** |
| paper trading validation | **INCONCLUSIVE** |
| real money readiness | **FAIL** |
| execution parity | **PASS** |
| forward experiments | **INCONCLUSIVE (running since 2026-12-04T19:10:29+00:00, day 0.1 of 90, 0 closed trades)** |

**Live eligibility: NOT ELIGIBLE.** Live trading stays locked (`make live-check` lists every failing item). Real-money readiness can only become PASS when all 20 requirements are PASS; technical completion is not profitability evidence.

## The 20 live requirements

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | passing research validation report | FAIL | research_v2/gates.json overall=NO_CANDIDATE_PASSED_DEVELOPMENT; V3 results.json overall=NO_V3_CANDIDATE_PASSED_DEVELOPMENT |
| 2 | positive independently evaluated OOS net returns | FAIL | no V2 or V3 candidate passed development gates; holdout sealed |
| 3 | statistically credible positive expectancy | FAIL | Holm-adjusted (cumulative m=77) p >= 0.05 or other gates failed for every V2 and V3 candidate |
| 4 | acceptable profit factor | FAIL | see STRATEGY_COMPARISON.md |
| 5 | acceptable maximum drawdown | FAIL | see STRATEGY_COMPARISON.md |
| 6 | successful stress testing | FAIL | only meaningful for a passing candidate |
| 7 | no unresolved data leakage | PASS | truncation test: no lookahead detected |
| 8 | no unresolved critical defects | PASS | tests failed=0 |
| 9 | successful prospective paper validation | PENDING | no approved strategy -> no approved prospective paper trial; 4 EXPERIMENTAL paper accounts running since 2026-12-04T19:10:29+00:00 (day 0.1/90) do not count as approved validation |
| 10 | successful exchange reconciliation testing | PENDING | offline adversarial tests pass (tests/test_exchange_reliability.py, failed=0); testnet: PASS; live reconciliation drill not run |
| 11 | verified security controls | PASS | security_status.json overall=PASS |
| 12 | verified exchange authorization and account eligibility | PENDING | owner: config/compliance.json |
| 13 | verified Pakistan compliance (PVARA) | PENDING | owner: verify licence on the regulator's register |
| 14 | independent human/qualified external review | PENDING | reports/INDEPENDENT_REVIEW.json absent |
| 15 | explicit owner authorization | PENDING | make live typed confirmation (not given) |
| 16 | predefined capital limit | PENDING | config/risk.live.json absent |
| 17 | verified API permissions | PENDING | owner |
| 18 | withdrawal permissions disabled | PENDING | owner |
| 19 | functioning emergency kill switch | PASS | kill-switch tests pass; drill on paper documented in RUNBOOK |
| 20 | secure production configuration | PENDING | config.live.json absent |

## V3 update (profitability validation and real-money preparation)

* V3 research (pre-registered, cumulative Holm m=77): **NO_V3_CANDIDATE_PASSED_DEVELOPMENT**. BO_V3@1h FAIL, BO_V3@4h INCONCLUSIVE, PORT_EQ_RISK FAIL, PORT_4H FAIL, PORT_V3 FAIL, PORT_EQ_RISK_RELMOM FAIL.
* Stop rule applied: no further optimisation on the development data; only prospective evidence can change the picture.
* Execution parity (research simulator vs Freqtrade) after fixing the fee-biased stop placement: 99.2% of entries matched, mean return ratio 0.991. See EXECUTION_PARITY_REPORT.md.
* Forward experiments: 4 isolated experimental paper accounts since 2026-12-04T19:10:29+00:00; INCONCLUSIVE until at least 90 days and 30 trades each (FORWARD_EXPERIMENTS.md).
* Exchange reliability: adversarial offline tests pass; testnet PASS (docs/TESTNET_SETUP.md, docs/EXCHANGE_RELIABILITY.md).
* The locked holdout was not opened. The boundary audit passes (research_v3/holdout_audit.json).

**Real-money verdict: NOT READY.** No strategy has statistically credible, independently validated profitability. Live trading stays locked, and the gates were not relaxed.

## V4 update (autonomous operations, forward validation, real-money readiness)

Requirement totals: **4 PASS, 6 FAIL, 10 PENDING** of 20. Live eligibility: **NOT ELIGIBLE**.

| V4 activation requirement | maps to | status |
|---|---|---|
| fully validated trading strategy | 1 | NOT MET |
| credible positive net expectancy | 3 | NOT MET |
| sufficient independent statistical evidence | 2, 3 | NOT MET |
| successful locked-holdout evaluation under an authorized frozen protocol | 2 | NOT MET |
| sufficient approved prospective paper evidence | 9 | NOT MET |
| verified exchange execution behaviour | 10 | NOT MET |
| safe restart and order reconciliation | 10 | NOT MET |
| verified protective orders | 6, 10 | NOT MET |
| independent qualified review | 14 | NOT MET |
| verified applicable Pakistan regulatory compliance | 13 | NOT MET |
| verified exchange account eligibility | 12 | NOT MET |
| secure API credentials | 17, 20 | NOT MET |
| disabled withdrawal permissions | 18 | NOT MET |
| explicit owner approval | 15 | NOT MET |
| explicit maximum capital allocation | 16 | NOT MET |

* Forward experiments: 5 experimental paper accounts (incl. EXP_BO4H_V3_v1 for BO_V3@4h). Pre-registered single confirmatory test per account at a power-based trade count; at current trade frequency the first confirmatory tests are about 6-8 years away (PROSPECTIVE_VALIDATION_PROTOCOL.md).
* Execution: write-ahead order journal with automatic lookup-based reconciliation (EXECUTION_RELIABILITY.md). Testnet: PASS. The live preflight now refuses without a complete passing testnet run.
* Operations: 14 databases intact; backups verified=True; restore test PASS; outages are recorded automatically.
* Holdout: sealed, not opened. Integrity audit: rule-based families: SEALED for performance but information-exposed; ML forecasting: PARTIALLY CONTAMINATED (AI-shadow trained inside the window) (HOLDOUT_INTEGRITY.md).
* After any legitimate future activation, routine trades within the approved strategy, capital and risk limits would run automatically. Capital increases, material strategy changes and risk-limit increases need explicit owner authorization. The system never deposits, borrows, uses leverage, or raises risk after losses.

**Real-money verdict: NOT READY.** No strategy has credible, independently validated profitability; exchange-side execution is unverified; the legal, review, credential and owner items are open.

## V5 update (practical validation and final operational review)

Requirements: **4 PASS, 6 FAIL, 10 PENDING** of 20 (unchanged). Live eligibility: **NOT ELIGIBLE**.

* **No statistically defensible forward-only validation shorter than several years exists** (BO_V3@4h: median about 6.2 years even with the full historical edge; power at 200 trades only 23% if the true edge is half). See STATISTICAL_POWER_REVIEW.md and PRACTICAL_VALIDATION_REVIEW.md.
* Two proposals await the owner (neither applied): a pre-registered cross-market replication of the frozen rule (INDEPENDENT_EVIDENCE_PROPOSAL.md) and anytime-valid forward monitoring (prospective-v5.0).
* Order execution: 2 safety defects fixed (premature 'not placed', cancellation of protective orders); the live journal is verified on Freqtrade's real order path offline (ORDER_EXECUTION_SAFETY_REVIEW.md). Testnet still PENDING.
* Operations: all 5 experiment accounts evaluate every candle; the Mac runs on battery with sleep after ~20 min idle on power. Owner action required (docs/OWNER_QUICKSTART.md).

**Real-money verdict: NOT READY.** No strategy has credible evidence of profitability, and none can obtain it quickly from forward data. Engineering is not the bottleneck.

## V6 update (testnet, cross-market validation, operations)

Requirements: **4 PASS, 6 FAIL, 10 PENDING** of 20. Live eligibility: **NOT ELIGIBLE**.

* Exchange testnet integration: **PASS** (11/11 checks, real-clock reconciliation, cleanup clean). It verifies exchange behaviour and the order journal, not Freqtrade's live loop (still PENDING).
* Cross-market replication of the frozen BO_V3@4h rule: **INCONCLUSIVE**. Positive on average across 8 new markets (649 trades, PF 1.80), but not significant (p 0.050 vs 0.01), dominated by a few trades, and the realistic portfolio breached the 10% drawdown limit. No commercially usable edge is demonstrated.
* Requirement 10 stays PENDING: testnet passed, but Freqtrade's production order loop has never run against an exchange.

**Real-money verdict: NOT READY.** Active strategy research has reached its pre-registered end point.
