# Stress-test report

Two kinds of stress testing are reported separately: **historical/economic stress** (research simulator and Freqtrade backtests on public data) and **software stress** (automated tests with offline fixtures; no exchange or testnet was contacted).

## V2 research candidates (top 3 by Holm-adjusted p, none passed)

### C_breakout@1h

| Scenario | Expectancy (bp eq.) / result |
|---|---|
| costs_x2 | 10.45 |
| slippage_plus_0.1pct | 13.74 |
| stop_slippage_0.3pct | 16.93 |
| missed_fills_10pct | 21.45 |
| partial_fills_50pct_on_25pct | 16.48 |

Crash windows (trades entered inside the window):

| Window | Trades | Net (eq.) | OOS? |
|---|---|---|---|
| 2018_bear | 0 | 0.00% | no (training era) |
| covid_crash | 2 | -1.00% | yes |
| may_2021 | 0 | 0.00% | yes |
| luna_2022 | 6 | -2.67% | yes |
| ftx_2022 | 4 | -1.32% | yes |

Account-size scenarios (deployable rules: lot rounding down, 5 USDT minimum, daily loss, cooldown; left: with the 10% drawdown halt, right: without):

| Start USDT | Trades taken / offered | Skipped (reasons) | Net return (halt) | Halted? | Net return (no halt) | Max realised DD (no halt) |
|---|---|---|---|---|---|---|
| 50 | 370 / 541 | {'below_min_notional': 3, 'cooldown': 14, 'drawdown_halt': 154} | 126.8% | True | 169.5% | 15.0% |
| 100 | 373 / 541 | {'cooldown': 14, 'drawdown_halt': 154} | 123.7% | True | 165.7% | 15.0% |
| 250 | 373 / 541 | {'cooldown': 14, 'drawdown_halt': 154} | 123.8% | True | 165.8% | 15.1% |
| 500 | 373 / 541 | {'cooldown': 14, 'drawdown_halt': 154} | 123.8% | True | 165.9% | 15.1% |
| 1000 | 373 / 541 | {'cooldown': 14, 'drawdown_halt': 154} | 123.9% | True | 165.9% | 15.1% |
| 5000 | 373 / 541 | {'cooldown': 14, 'drawdown_halt': 154} | 123.9% | True | 165.9% | 15.1% |

### C_breakout@1h+gated

| Scenario | Expectancy (bp eq.) / result |
|---|---|
| costs_x2 | 10.71 |
| slippage_plus_0.1pct | 14.17 |
| stop_slippage_0.3pct | 17.33 |
| missed_fills_10pct | 21.39 |
| partial_fills_50pct_on_25pct | 21.47 |

Crash windows (trades entered inside the window):

| Window | Trades | Net (eq.) | OOS? |
|---|---|---|---|
| 2018_bear | 0 | 0.00% | no (training era) |
| covid_crash | 2 | -1.00% | yes |
| may_2021 | 0 | 0.00% | yes |
| luna_2022 | 6 | -2.67% | yes |
| ftx_2022 | 4 | -1.32% | yes |

Account-size scenarios (deployable rules: lot rounding down, 5 USDT minimum, daily loss, cooldown; left: with the 10% drawdown halt, right: without):

| Start USDT | Trades taken / offered | Skipped (reasons) | Net return (halt) | Halted? | Net return (no halt) | Max realised DD (no halt) |
|---|---|---|---|---|---|---|
| 50 | 293 / 460 | {'cooldown': 13, 'drawdown_halt': 154} | 96.7% | True | 133.6% | 15.0% |
| 100 | 293 / 460 | {'cooldown': 13, 'drawdown_halt': 154} | 97.0% | True | 134.0% | 15.0% |
| 250 | 293 / 460 | {'cooldown': 13, 'drawdown_halt': 154} | 96.9% | True | 133.9% | 15.1% |
| 500 | 293 / 460 | {'cooldown': 13, 'drawdown_halt': 154} | 97.0% | True | 134.0% | 15.1% |
| 1000 | 293 / 460 | {'cooldown': 13, 'drawdown_halt': 154} | 97.0% | True | 134.0% | 15.1% |
| 5000 | 293 / 460 | {'cooldown': 13, 'drawdown_halt': 154} | 97.1% | True | 134.0% | 15.1% |

### C_breakout@4h

| Scenario | Expectancy (bp eq.) / result |
|---|---|
| costs_x2 | 23.07 |
| slippage_plus_0.1pct | 24.73 |
| stop_slippage_0.3pct | 27.43 |
| missed_fills_10pct | 25.90 |
| partial_fills_50pct_on_25pct | 26.85 |

Crash windows (trades entered inside the window):

| Window | Trades | Net (eq.) | OOS? |
|---|---|---|---|
| 2018_bear | 0 | 0.00% | no (training era) |
| covid_crash | 1 | -0.50% | yes |
| may_2021 | 0 | 0.00% | yes |
| luna_2022 | 1 | -0.50% | yes |
| ftx_2022 | 1 | 0.00% | yes |

Account-size scenarios (deployable rules: lot rounding down, 5 USDT minimum, daily loss, cooldown; left: with the 10% drawdown halt, right: without):

| Start USDT | Trades taken / offered | Skipped (reasons) | Net return (halt) | Halted? | Net return (no halt) | Max realised DD (no halt) |
|---|---|---|---|---|---|---|
| 50 | 78 / 149 | {'cooldown': 1, 'below_min_notional': 70} | 36.1% | False | 36.1% | 3.3% |
| 100 | 148 / 149 | {'cooldown': 1} | 49.7% | False | 49.7% | 3.3% |
| 250 | 148 / 149 | {'cooldown': 1} | 49.9% | False | 49.9% | 3.4% |
| 500 | 148 / 149 | {'cooldown': 1} | 50.0% | False | 50.0% | 3.4% |
| 1000 | 148 / 149 | {'cooldown': 1} | 50.1% | False | 50.1% | 3.4% |
| 5000 | 148 / 149 | {'cooldown': 1} | 50.1% | False | 50.1% | 3.4% |

## V1 LightGBM strategy (Freqtrade backtests, 2022-01 → 2025-06)

| Run | Trades | Net return | Profit factor | Max DD |
|---|---|---|---|---|
| lgbm | 39 | -3.73% | 0.39 | 4.17% |
| lgbm_stress_fee | 40 | -8.49% | 0.10 | 8.60% |
| lgbm_slippage_stress | 37 | -6.70% | 0.16 | 6.82% |
| lgbm_missed_fills | 40 | -4.15% | 0.36 | 4.59% |
| lgbm_diag_nohalt | 39 | -3.73% | 0.39 | 4.17% |
| rf | 11 | -1.42% | 0.22 | 1.57% |
| ema | 75 | -9.97% | 0.34 | 10.12% |
| ema_stress_fee | 44 | -10.16% | 0.13 | 10.23% |
| ema_slippage_stress | 53 | -10.11% | 0.20 | 10.20% |
| ema_diag_nohalt | 501 | -49.45% | 0.31 | 49.53% |
| random | 104 | -8.49% | 0.56 | 10.06% |
| random_diag_nohalt | 622 | -48.75% | 0.42 | 49.63% |

## Software stress (automated tests, offline fixtures)

Covered by the test suite: exchange API failure (orderbook errors → entries blocked, connectivity event), stale data, invalid/stale model, corrupted kill-switch file (treated as engaged), corrupted model-promotion state (nothing approved), unknown order states, pending/partial entries, duplicate-order retries, restarts with unresolved intents (dry-run cancels; live halts for review), exchange reconciliation failures (unknown orders, unexpected/missing balances, unreachable exchange → critical halt), consecutive losses (cooldown), daily loss and drawdown halts surviving restart, database snapshot/restore, scheduler job failures, live activation tampering.
Latest run: 970 tests, 0 failed, 0 skipped.

Not performed: exchange testnet runs (need owner-created testnet keys), real network-partition tests against an exchange, multi-day soak tests, load tests.

