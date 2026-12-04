# Live-readiness report

Generated 2026-12-04T19:36 UTC · git `unknown` · code fingerprint `913feb7f6449d632…`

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
| forward experiments | **INCONCLUSIVE (running since 2026-12-04T19:10:29+00:00, day 0.0 of 90, 0 closed trades)** |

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
| 9 | successful prospective paper validation | PENDING | no approved strategy -> no approved prospective paper trial; 4 EXPERIMENTAL paper accounts running since 2026-12-04T19:10:29+00:00 (day 0.0/90) do not count as approved validation |
| 10 | successful exchange reconciliation testing | PENDING | offline adversarial tests pass (tests/test_exchange_reliability.py, failed=0); testnet: PENDING (owner-created testnet keys needed); live reconciliation drill not run |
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
* Exchange reliability: adversarial offline tests pass; testnet PENDING (owner-created testnet keys needed) (docs/TESTNET_SETUP.md, docs/EXCHANGE_RELIABILITY.md).
* The locked holdout was not opened. The boundary audit passes (research_v3/holdout_audit.json).

**Real-money verdict: NOT READY.** No strategy has statistically credible, independently validated profitability. Live trading stays locked, and the gates were not relaxed.
