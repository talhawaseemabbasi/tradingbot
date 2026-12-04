# Live-readiness report

Generated 2026-12-04T10:50 UTC · git `39cd84f` · code fingerprint `e46923d85700495d…`

## Verdicts

| Area | Verdict |
|---|---|
| software correctness | **INCONCLUSIVE** |
| research validity | **INCONCLUSIVE** |
| profitability evidence | **FAIL** |
| risk management | **INCONCLUSIVE** |
| security | **PASS** |
| paper trading validation | **INCONCLUSIVE** |
| real money readiness | **FAIL** |

**Live eligibility: NOT ELIGIBLE.** Live trading stays locked (`make live-check` lists every failing item). Real-money readiness can only become PASS when all 20 requirements are PASS; technical completion is not profitability evidence.

## The 20 live requirements

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | passing research validation report | FAIL | research_v2/gates.json overall=NO_CANDIDATE_PASSED_DEVELOPMENT |
| 2 | positive independently evaluated OOS net returns | FAIL | no candidate passed; holdout sealed |
| 3 | statistically credible positive expectancy | FAIL | Holm-adjusted bootstrap p >= 0.05 for every candidate |
| 4 | acceptable profit factor | FAIL | see STRATEGY_COMPARISON.md |
| 5 | acceptable maximum drawdown | FAIL | see STRATEGY_COMPARISON.md |
| 6 | successful stress testing | FAIL | only meaningful for a passing candidate |
| 7 | no unresolved data leakage | FAIL | truncation test: None |
| 8 | no unresolved critical defects | FAIL | tests failed=None |
| 9 | successful prospective paper validation | PENDING | continuous paper days=0 (needs >= 90 with a validated strategy) |
| 10 | successful exchange reconciliation testing | PENDING | offline tests only; testnet/live reconciliation not run |
| 11 | verified security controls | PASS | security_status.json overall=PASS |
| 12 | verified exchange authorization and account eligibility | PENDING | owner: config/compliance.json |
| 13 | verified Pakistan compliance (PVARA) | PENDING | owner: verify licence on the regulator's register |
| 14 | independent human/qualified external review | PENDING | reports/INDEPENDENT_REVIEW.json absent |
| 15 | explicit owner authorization | PENDING | make live typed confirmation (not given) |
| 16 | predefined capital limit | PENDING | config/risk.live.json absent |
| 17 | verified API permissions | PENDING | owner |
| 18 | withdrawal permissions disabled | PENDING | owner |
| 19 | functioning emergency kill switch | FAIL | kill-switch tests pass; drill on paper documented in RUNBOOK |
| 20 | secure production configuration | PENDING | config.live.json absent |
