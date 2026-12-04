# Strategy comparison (V2, development walk-forward OOS)

Generated 2026-12-04T10:50 UTC from measured results (research code `d9753774b8e8`, protocol `config/research_v2.json`). OOS period 2019-01-01 → 2025-06-01 (13 six-month blocks; every block's parameters were selected on earlier data only).

Returns are per-trade P&L as a fraction of equity under 0.5%-risk sizing (expectancy in basis points of equity). Costs: 0.15%/side all-in + 0.05% extra on stops. Net return compounds those trade returns. Max DD is on compounded trade equity without the permanent drawdown halt (see protocol).

Holm correction over **71 candidates**. Deflated Sharpe uses **263** trials. Overall development verdict: **NO_CANDIDATE_PASSED_DEVELOPMENT**.

| Strategy | Model | TF | Trades | Win rate | Net return | Expectancy (bp eq.) | Profit factor | Max DD | Cost drag | Holm p | Random-entry p | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C_breakout | none (rules) | 1h | 541 | 32.0% | 183.5% | 20.09 | 1.67 | 14.4% | 38.3% | 0.082 | 0.005 | **FAIL** |
| C_breakout | none (rules) | 1h | 460 | 31.1% | 150.2% | 20.82 | 1.66 | 14.4% | 34.4% | 0.108 | 0.005 | **FAIL** |
| C_breakout | none (rules) | 4h | 149 | 40.9% | 50.3% | 28.05 | 2.31 | 3.4% | 4.3% | 0.108 | 0.030 | **INCONCLUSIVE** |
| D_momentum | none (rules) | 4h | 255 | 47.5% | 33.1% | 11.45 | 1.62 | 4.4% | 9.9% | 0.442 | 0.005 | **FAIL** |
| F2_unfiltered | none (rules) | 4h | 400 | 40.2% | 81.3% | 15.37 | 1.67 | 7.0% | 16.3% | 0.442 | — | **FAIL** |
| ADAPTIVE | none (rules) | 1h | 612 | 30.7% | 116.9% | 13.30 | 1.45 | 15.7% | 41.7% | 0.575 | 0.005 | **FAIL** |
| ADAPTIVE | none (rules) | 4h | 292 | 43.2% | 47.9% | 13.84 | 1.63 | 6.4% | 10.5% | 0.612 | 0.005 | **FAIL** |
| C_breakout | none (rules) | 4h | 92 | 43.5% | 26.0% | 25.74 | 2.36 | 3.4% | 2.7% | 0.672 | 0.005 | **INCONCLUSIVE** |
| D_momentum | none (rules) | 4h | 227 | 46.3% | 23.4% | 9.48 | 1.51 | 3.7% | 8.8% | 0.799 | 0.005 | **FAIL** |
| ADAPTIVE | none (rules) | 15m | 1687 | 30.7% | -28.1% | -1.64 | 0.94 | 42.8% | 156.8% | 1.000 | 0.005 | **FAIL** |
| ADAPTIVE | none (rules) | 1d | 24 | 41.7% | -0.5% | -1.81 | 0.91 | 2.6% | 0.3% | 1.000 | 0.761 | **INCONCLUSIVE** |
| A_trend | none (rules) | 15m | 244 | 23.8% | -14.6% | -6.30 | 0.75 | 15.8% | 20.7% | 1.000 | 0.428 | **FAIL** |
| A_trend | none (rules) | 15m | 149 | 23.5% | -8.0% | -5.43 | 0.77 | 10.0% | 13.2% | 1.000 | 0.289 | **INCONCLUSIVE** |
| A_trend | none (rules) | 1h | 206 | 32.0% | 15.6% | 7.42 | 1.28 | 10.4% | 11.1% | 1.000 | 0.070 | **FAIL** |
| A_trend | none (rules) | 1h | 145 | 29.7% | 4.2% | 3.27 | 1.12 | 10.4% | 8.0% | 1.000 | 0.348 | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 15m | 29 | 48.3% | -3.7% | -13.06 | 0.44 | 4.2% | 2.8% | 1.000 | 0.632 | **FAIL** |
| C_breakout | none (rules) | 15m | 1781 | 31.0% | -3.3% | 0.17 | 1.01 | 48.3% | 168.5% | 1.000 | 0.005 | **FAIL** |
| C_breakout | none (rules) | 15m | 1491 | 30.9% | -14.3% | -0.69 | 0.98 | 39.3% | 139.0% | 1.000 | 0.005 | **FAIL** |
| D_momentum | none (rules) | 15m | 707 | 43.1% | 19.9% | 2.77 | 1.13 | 12.6% | 59.0% | 1.000 | 0.005 | **FAIL** |
| D_momentum | none (rules) | 15m | 456 | 43.2% | 4.6% | 1.16 | 1.05 | 12.1% | 36.0% | 1.000 | 0.005 | **FAIL** |
| D_momentum | none (rules) | 1d | 25 | 44.0% | 0.5% | 1.97 | 1.10 | 2.6% | 0.3% | 1.000 | 0.577 | **INCONCLUSIVE** |
| D_momentum | none (rules) | 1d | 24 | 41.7% | -0.5% | -1.81 | 0.91 | 2.6% | 0.3% | 1.000 | 0.786 | **INCONCLUSIVE** |
| D_momentum | none (rules) | 1h | 369 | 35.5% | 5.5% | 1.72 | 1.07 | 16.3% | 20.0% | 1.000 | 0.010 | **FAIL** |
| D_momentum | none (rules) | 1h | 305 | 35.7% | 0.8% | 0.51 | 1.02 | 12.2% | 16.5% | 1.000 | 0.040 | **FAIL** |
| E_pullback | none (rules) | 15m | 36 | 27.8% | -7.1% | -20.43 | 0.35 | 7.1% | 3.9% | 1.000 | 0.751 | **FAIL** |
| E_pullback | none (rules) | 1h | 69 | 42.0% | 1.7% | 2.67 | 1.10 | 4.0% | 5.1% | 1.000 | 0.124 | **INCONCLUSIVE** |
| E_pullback | none (rules) | 1h | 46 | 39.1% | 0.2% | 0.58 | 1.02 | 3.6% | 3.1% | 1.000 | 0.219 | **INCONCLUSIVE** |
| E_pullback | none (rules) | 4h | 90 | 35.6% | -0.4% | -0.21 | 0.99 | 5.0% | 3.4% | 1.000 | 0.557 | **INCONCLUSIVE** |
| E_pullback | none (rules) | 4h | 81 | 35.8% | -0.1% | 0.09 | 1.00 | 5.2% | 3.0% | 1.000 | 0.562 | **INCONCLUSIVE** |
| F1_lightgbm_reg_h16 | lightgbm_reg | 15m | 1795 | 43.6% | -32.4% | -2.02 | 0.91 | 39.0% | 115.1% | 1.000 | — | **FAIL** |
| F1_lightgbm_reg_h16 | lightgbm_reg | 1h | 3136 | 42.5% | -38.8% | -1.40 | 0.94 | 56.0% | 189.1% | 1.000 | — | **FAIL** |
| F1_lightgbm_reg_h16 | lightgbm_reg | 4h | 1478 | 43.6% | 4.4% | 0.47 | 1.02 | 37.9% | 56.2% | 1.000 | — | **FAIL** |
| F1_lightgbm_reg_h4 | lightgbm_reg | 15m | 1110 | 49.5% | 2.8% | 0.35 | 1.02 | 18.2% | 57.8% | 1.000 | — | **FAIL** |
| F1_lightgbm_reg_h4 | lightgbm_reg | 1h | 1252 | 46.7% | -22.4% | -1.97 | 0.86 | 26.7% | 49.7% | 1.000 | — | **FAIL** |
| F1_lightgbm_reg_h4 | lightgbm_reg | 4h | 2120 | 47.2% | -19.0% | -0.93 | 0.93 | 30.3% | 71.2% | 1.000 | — | **FAIL** |
| F1_logistic_h16 | logistic | 15m | 833 | 43.2% | -6.5% | -0.59 | 0.98 | 29.9% | 47.3% | 1.000 | — | **FAIL** |
| F1_logistic_h16 | logistic | 1h | 1233 | 44.2% | -32.2% | -3.01 | 0.87 | 44.3% | 60.6% | 1.000 | — | **FAIL** |
| F1_logistic_h16 | logistic | 4h | 704 | 43.0% | -12.3% | -1.70 | 0.93 | 27.7% | 20.4% | 1.000 | — | **FAIL** |
| F1_logistic_h4 | logistic | 15m | 606 | 45.7% | -3.8% | -0.49 | 0.98 | 15.9% | 28.2% | 1.000 | — | **FAIL** |
| F1_logistic_h4 | logistic | 1h | 552 | 47.8% | -15.6% | -3.01 | 0.82 | 18.6% | 18.8% | 1.000 | — | **FAIL** |
| F1_logistic_h4 | logistic | 4h | 549 | 49.7% | -1.5% | -0.22 | 0.98 | 10.2% | 12.9% | 1.000 | — | **FAIL** |
| F2_lightgbm | lightgbm | 15m | 235 | 34.0% | -10.1% | -4.28 | 0.84 | 18.0% | 25.9% | 1.000 | 0.060 | **FAIL** |
| F2_lightgbm | lightgbm | 1h | 848 | 36.2% | 2.2% | 0.55 | 1.02 | 31.4% | 59.9% | 1.000 | 0.453 | **FAIL** |
| F2_lightgbm | lightgbm | 4h | 51 | 35.3% | -2.3% | -4.37 | 0.81 | 5.0% | 1.6% | 1.000 | 0.398 | **INCONCLUSIVE** |
| F2_logistic | logistic | 15m | 570 | 38.4% | -29.8% | -6.08 | 0.75 | 31.5% | 60.9% | 1.000 | 0.035 | **FAIL** |
| F2_logistic | logistic | 1h | 767 | 40.2% | 26.2% | 3.32 | 1.14 | 23.6% | 54.9% | 1.000 | 0.353 | **FAIL** |
| F2_logistic | logistic | 4h | 46 | 37.0% | -0.7% | -1.36 | 0.94 | 3.5% | 1.5% | 1.000 | 0.164 | **INCONCLUSIVE** |
| F2_random_forest | random_forest | 15m | 424 | 33.0% | -33.4% | -9.39 | 0.67 | 36.7% | 49.1% | 1.000 | 0.408 | **FAIL** |
| F2_random_forest | random_forest | 1h | 661 | 39.5% | 18.1% | 2.79 | 1.12 | 23.5% | 49.8% | 1.000 | 0.164 | **FAIL** |
| F2_random_forest | random_forest | 4h | 47 | 36.2% | -1.1% | -2.13 | 0.90 | 4.7% | 1.5% | 1.000 | 0.129 | **INCONCLUSIVE** |
| F2_unfiltered | none (rules) | 15m | 6104 | 27.7% | -99.8% | -9.81 | 0.63 | 99.8% | 737.4% | 1.000 | — | **FAIL** |
| F2_unfiltered | none (rules) | 1h | 1548 | 37.5% | 30.0% | 1.99 | 1.08 | 30.2% | 116.5% | 1.000 | — | **FAIL** |
| F2_xgboost | xgboost | 15m | 304 | 37.8% | -8.0% | -2.48 | 0.90 | 17.1% | 33.2% | 1.000 | 0.020 | **FAIL** |
| F2_xgboost | xgboost | 1h | 655 | 35.9% | -16.9% | -2.57 | 0.90 | 30.8% | 45.6% | 1.000 | 0.781 | **FAIL** |
| F2_xgboost | xgboost | 4h | 48 | 35.4% | -2.4% | -4.90 | 0.79 | 5.4% | 1.5% | 1.000 | 0.642 | **INCONCLUSIVE** |
| A_trend | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| A_trend | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| A_trend | none (rules) | 4h | 11 | 18.2% | 7.7% | 70.86 | 3.09 | 3.2% | 0.5% | — | 0.025 | **INCONCLUSIVE** |
| A_trend | none (rules) | 4h | 8 | 25.0% | 9.0% | 112.49 | 4.56 | 2.0% | 0.4% | — | 0.005 | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 15m | 3 | 33.3% | -0.8% | -25.40 | 0.26 | 1.0% | 0.3% | — | 0.910 | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 1h | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 1h | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 4h | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| B_mean_reversion | none (rules) | 4h | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| C_breakout | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| C_breakout | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| E_pullback | none (rules) | 15m | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| E_pullback | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |
| E_pullback | none (rules) | 1d | 0 | — | — | — | — | — | — | — | — | **INCONCLUSIVE** |

## Benchmarks (same period)

| Benchmark | Trades | Net return | Max DD | Notes |
|---|---|---|---|---|
| Cash | 0 | 0.00% | 0.00% | — |
| Buy & hold 50/50 BTC/ETH | 2 | 2182.5% | 76.9% | full exposure, no risk gate; daily Sharpe 1.05 |
| EMA baseline (V1 rule, 15m) | 2858 | -97.4% | 97.4% | fixed rule, no selection |
| Random entries | — | — | — | per-candidate random-entry benchmark (same exits, same trade counts per block, 200 draws) → column "Random-entry p" |

Status legend: DEV_PASS = every pre-registered gate passed; FAIL = at least one gate failed; INCONCLUSIVE = too few trades (or a check could not be evaluated) without a statistically clear loss.

## Failed gate checks per candidate

- **C_breakout@1h** (FAIL): failed holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe
- **C_breakout@1h+gated** (FAIL): failed holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe
- **C_breakout@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, deflated_sharpe
- **D_momentum@4h** (FAIL): failed holm_significant_positive_expectancy, deflated_sharpe
- **F2_unfiltered@4h** (FAIL): failed holm_significant_positive_expectancy, regime_stability, deflated_sharpe; not evaluated beats_random_entries
- **ADAPTIVE@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, regime_stability, deflated_sharpe
- **ADAPTIVE@4h** (FAIL): failed holm_significant_positive_expectancy, deflated_sharpe
- **C_breakout@4h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, deflated_sharpe
- **D_momentum@4h+gated** (FAIL): failed holm_significant_positive_expectancy, regime_stability, deflated_sharpe
- **ADAPTIVE@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe
- **ADAPTIVE@1d** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **A_trend@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **A_trend@15m+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **A_trend@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, beats_random_entries, deflated_sharpe
- **A_trend@1h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, both_pairs_positive, deflated_sharpe
- **B_mean_reversion@15m** (FAIL): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **C_breakout@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe
- **C_breakout@15m+gated** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe
- **D_momentum@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, deflated_sharpe
- **D_momentum@15m+gated** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe
- **D_momentum@1d** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **D_momentum@1d+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **D_momentum@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, deflated_sharpe
- **D_momentum@1h+gated** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe
- **E_pullback@15m** (FAIL): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **E_pullback@1h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, both_pairs_positive, deflated_sharpe
- **E_pullback@1h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, both_pairs_positive, deflated_sharpe
- **E_pullback@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, both_pairs_positive, deflated_sharpe
- **E_pullback@4h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, both_pairs_positive, deflated_sharpe
- **F1_lightgbm_reg_h16@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_lightgbm_reg_h16@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_lightgbm_reg_h16@4h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, deflated_sharpe; not evaluated beats_random_entries
- **F1_lightgbm_reg_h4@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, deflated_sharpe; not evaluated beats_random_entries
- **F1_lightgbm_reg_h4@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_lightgbm_reg_h4@4h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_logistic_h16@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_logistic_h16@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_logistic_h16@4h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_logistic_h4@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_logistic_h4@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F1_logistic_h4@4h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F2_lightgbm@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, both_pairs_positive, deflated_sharpe
- **F2_lightgbm@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, deflated_sharpe, ml_improves_on_same_candidates
- **F2_lightgbm@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe, ml_improves_on_same_candidates
- **F2_logistic@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe
- **F2_logistic@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, deflated_sharpe
- **F2_logistic@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe, ml_improves_on_same_candidates
- **F2_random_forest@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **F2_random_forest@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, deflated_sharpe
- **F2_random_forest@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe, ml_improves_on_same_candidates
- **F2_unfiltered@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **F2_unfiltered@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, deflated_sharpe; not evaluated beats_random_entries
- **F2_xgboost@15m** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, regime_stability, both_pairs_positive, deflated_sharpe
- **F2_xgboost@1h** (FAIL): failed holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe, ml_improves_on_same_candidates
- **F2_xgboost@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe, ml_improves_on_same_candidates
- **A_trend@1d** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **A_trend@1d+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **A_trend@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, regime_stability, both_pairs_positive, deflated_sharpe
- **A_trend@4h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, regime_stability, both_pairs_positive, deflated_sharpe
- **B_mean_reversion@15m+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive, deflated_sharpe
- **B_mean_reversion@1d** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **B_mean_reversion@1d+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **B_mean_reversion@1h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **B_mean_reversion@1h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **B_mean_reversion@4h** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **B_mean_reversion@4h+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **C_breakout@1d** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **C_breakout@1d+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **E_pullback@15m+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **E_pullback@1d** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
- **E_pullback@1d+gated** (INCONCLUSIVE): failed sample_size, holm_significant_positive_expectancy, profit_factor, max_drawdown, cost_stress_2x, block_stability, regime_stability, both_pairs_positive, deflated_sharpe; not evaluated beats_random_entries
