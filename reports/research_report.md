# TradeMind AI - Research Report

Generated 2026-12-04T20:36:33.850018+00:00 from actual Freqtrade backtest exports. Nothing here is a forecast.
Profitability is an unproven hypothesis; a backtest - even a good one - does not establish future profit.

## Development period (20220101 -> 20250601, identical dates and starting balance 100 USDT for every row)

| Run | Trades | Win% | Avg win | Avg loss | Expectancy/trade | Profit factor | Net return | Max DD (MTM) | Sharpe (daily, ann.) | Sortino | Exposure | Turnover/yr | Fees paid | Last entry |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cash | 0 | n/a | n/a | n/a | n/a | n/a | 0.00% | 0.00% | n/a | n/a | 0.0% | n/a | 0.00 | - |
| buy_and_hold | 2 | 50.0% | 61.51 | -15.72 | 46.668% | 3.91 | 45.79% | 68.79% | 0.47 | 0.67 | 100.0% | 0.7 | 0.36 | 2022-01-01 |
| random | 104 | 26.9% | 0.38 | -0.25 | -0.215% | 0.56 | -8.49% | 10.06% | -1.27 | -1.56 | 0.4% | 23.8 | 11.26 | 2022-07-28 |
| ema | 75 | 25.3% | 0.27 | -0.27 | -0.403% | 0.34 | -9.97% | 10.12% | -1.64 | -1.85 | 0.3% | 17.7 | 8.23 | 2022-07-29 |
| lgbm | 39 | 35.9% | 0.17 | -0.25 | -0.315% | 0.39 | -3.73% | 4.17% | -1.19 | -1.36 | 0.2% | 8.0 | 4.03 | 2025-05-21 |
| rf | 11 | 27.3% | 0.13 | -0.23 | -0.266% | 0.22 | -1.42% | 1.57% | -0.98 | -0.98 | 0.0% | 3.2 | 1.61 | 2024-06-06 |
| random_stress_fee | 58 | 19.0% | 0.42 | -0.31 | -0.430% | 0.31 | -10.20% | 10.27% | -1.82 | -2.00 | 0.1% | 14.3 | 13.21 | 2022-04-21 |
| ema_stress_fee | 44 | 13.6% | 0.26 | -0.31 | -0.598% | 0.13 | -10.16% | 10.23% | -1.86 | -1.99 | 0.1% | 11.3 | 10.44 | 2022-05-31 |
| lgbm_stress_fee | 40 | 17.5% | 0.14 | -0.29 | -0.666% | 0.10 | -8.49% | 8.60% | -1.91 | -1.95 | 0.1% | 8.2 | 8.19 | 2025-05-21 |
| random_slippage_stress | 64 | 20.3% | 0.47 | -0.30 | -0.344% | 0.40 | -9.07% | 9.94% | -1.68 | -1.99 | 0.2% | 16.1 | 12.56 | 2022-06-01 |
| ema_slippage_stress | 53 | 18.9% | 0.25 | -0.29 | -0.514% | 0.20 | -10.11% | 10.20% | -1.82 | -1.99 | 0.1% | 13.3 | 10.25 | 2022-07-06 |
| lgbm_slippage_stress | 37 | 24.3% | 0.14 | -0.29 | -0.566% | 0.16 | -6.70% | 6.82% | -1.71 | -1.79 | 0.1% | 7.6 | 6.38 | 2025-05-21 |
| lgbm_missed_fills | 40 | 35.0% | 0.17 | -0.25 | -0.329% | 0.36 | -4.15% | 4.59% | -1.27 | -1.43 | 0.2% | 8.3 | 4.17 | 2025-05-21 |
| random_diag_nohalt | 622 | 26.5% | 0.21 | -0.18 | -0.246% | 0.42 | -48.75% | 49.63% | -4.28 | -5.15 | 2.6% | 161.7 | 59.24 | 2024-09-22 |
| ema_diag_nohalt | 501 | 20.2% | 0.22 | -0.18 | -0.313% | 0.31 | -49.45% | 49.53% | -5.02 | -5.63 | 1.7% | 127.0 | 46.87 | 2025-01-19 |
| lgbm_diag_nohalt | 39 | 35.9% | 0.17 | -0.25 | -0.315% | 0.39 | -3.73% | 4.17% | -1.19 | -1.36 | 0.2% | 8.0 | 4.03 | 2025-05-21 |

Fees: base runs use 0.15% per side (0.10% taker + 0.02% half-spread + 0.03% slippage); *_stress_fee runs use 0.30% per side. lgbm_missed_fills randomly drops 10% of approved entries. Averages are in USDT.

### Regime breakdown (BTC 30-day trend/volatility at trade entry)

| Run | bull | bear | sideways | high_vol | unknown |
|---|---|---|---|---|---|
| random | 36 tr, -0.146% | 6 tr, -0.413% | 43 tr, -0.207% | 19 tr, -0.301% | - |
| ema | 23 tr, -0.595% | 6 tr, -0.879% | 31 tr, -0.160% | 15 tr, -0.420% | - |
| lgbm | 32 tr, -0.263% | - | 7 tr, -0.551% | - | - |
| rf | 7 tr, -0.235% | - | 4 tr, -0.319% | - | - |
| random_diag_nohalt | 310 tr, -0.232% | 15 tr, -0.333% | 265 tr, -0.243% | 32 tr, -0.364% | - |
| ema_diag_nohalt | 276 tr, -0.312% | 7 tr, -0.849% | 196 tr, -0.288% | 22 tr, -0.368% | - |
| lgbm_diag_nohalt | 32 tr, -0.263% | - | 7 tr, -0.551% | - | - |

### Uncertainty (circular block bootstrap, 95% intervals)

| Run | Net return CI | Sharpe CI | Expectancy/trade CI |
|---|---|---|---|
| buy_and_hold | 43.06% [-82.35%, 1004.29%] | 0.47 [-0.62, 1.56] | insufficient data |
| random | -8.49% [-14.90%, -2.70%] | -1.27 [-2.29, -0.41] | -0.21% [-0.36%, -0.06%] |
| ema | -9.97% [-16.92%, -3.55%] | -1.64 [-2.54, -0.71] | -0.40% [-0.57%, -0.18%] |
| lgbm | -3.73% [-7.70%, -0.22%] | -1.19 [-2.12, -0.09] | -0.31% [-0.47%, -0.15%] |
| rf | -1.42% [-4.38%, 0.00%] | -0.98 [-1.78, -0.54] | -0.27% [-0.37%, -0.13%] |
| random_diag_nohalt | -48.75% [-56.75%, -38.65%] | -4.28 [-5.65, -2.96] | -0.25% [-0.30%, -0.18%] |
| ema_diag_nohalt | -49.45% [-57.16%, -41.09%] | -5.02 [-6.18, -3.91] | -0.31% [-0.37%, -0.25%] |
| lgbm_diag_nohalt | -3.73% [-7.70%, -0.22%] | -1.19 [-2.12, -0.09] | -0.31% [-0.47%, -0.15%] |

### By calendar year (net profit USDT, trades)

- ema: 2022: -9.97 (75)
- lgbm: 2022: -0.71 (5), 2023: -0.14 (3), 2024: -2.93 (29), 2025: 0.04 (2)
- rf: 2024: -1.42 (11)
- ema_diag_nohalt: 2022: -16.43 (123), 2023: -17.93 (155), 2024: -13.80 (213), 2025: -1.29 (10)
- random_diag_nohalt: 2022: -17.10 (189), 2023: -19.09 (241), 2024: -12.56 (192)
- lgbm_diag_nohalt: 2022: -0.71 (5), 2023: -0.14 (3), 2024: -2.93 (29), 2025: 0.04 (2)

## Preregistered research gates (candidate: LightGBM model)

**Overall: FAIL**

| Gate | Status | Observed | Threshold |
|---|---|---|---|
| sample_size | INCONCLUSIVE | 39 | >= 100 closed OOS trades |
| positive_net_expectancy | FAIL | -0.00315 | > 0 (net of costs) |
| expectancy_ci_excludes_zero | INCONCLUSIVE | -0.00467 | 95% block-bootstrap lower bound > 0 |
| profit_factor | INCONCLUSIVE | 0.39316 | >= 1.5 |
| max_drawdown | PASS | 0.04169 | <= 0.1 |
| cost_stress | INCONCLUSIVE | -0.00666 | > 0 at stressed costs |
| regime_stability | INCONCLUSIVE | {'bull': 32, 'sideways': 7} | >= 3 regimes with enough trades |
| no_lookahead_bias | PASS | 0 | 0 biased signals/columns |
| tests_pass | PASS | 0 | 0 failing critical tests |
| holdout_uncontaminated | PASS | False | holdout evaluated with a single config |

- Gates are preregistered thresholds, not forecasts. PASS does not imply future profit.
- System remains PAPER-ONLY. Do not tune parameters to pass gates.
- Locked holdout has not been evaluated yet; gates use development walk-forward OOS only.

### Lookahead / recursive analysis

- lookahead_ema: no bias flagged
- recursive_ema: exit 0 - see reports/runs/analysis/recursive_ema.log (startup-candle variance; informational)
- lookahead_model: flagged only FreqAI target/prediction columns and derived signals ['&-fwd_ret', '&-fwd_ret_mean', '&-fwd_ret_std', 'do_predict', 'enter_long', 'enter_tag', 'exit_long', 'exit_tag']; explained by Freqtrade's documented FreqAI caveat because the direct truncation test passed
- truncation test: no lookahead detected (9598 rows compared, 4442 with valid predictions, 0 mismatched, max |diff| 0.0)

## Model governance (every weekly candidate, from the model registry)

| Period / model | Candidates | Promoted | Rejected | Mean eval IC | Share IC > 0 | Top rejection reasons |
|---|---|---|---|---|---|---|
| development / lgbm | 358 | 119 | 239 | 0.0449 | 73% | mae_worse_than_naive (144), worse_than_incumbent (121), ic_below_min (95), signals_lose_on_eval_window (74) |
| development / rf | 358 | 169 | 189 | 0.0322 | 68% | worse_than_incumbent (126), ic_below_min (113), mae_worse_than_naive (12), signals_lose_on_eval_window (5) |

IC = Spearman rank correlation between the candidate's predictions and realised labels on its own purged 7-day evaluation window (never used for fitting). Rejected candidates trade nothing in backtests.

## Data quality (reports/data_manifest.json)

Exchange: binance (public OHLCV, research source only). All files OK: True.

| Pair | TF | Rows | From | To | Missing candles (gaps) | Duplicates |
|---|---|---|---|---|---|---|
| BTC/USDT | 5m | 976523 | 2017-08-17 | 2026-12-04T19:45 | 1715 (25) | 0 |
| BTC/USDT | 15m | 325514 | 2017-08-17 | 2026-12-04T19:30 | 565 (25) | 0 |
| BTC/USDT | 1h | 81391 | 2017-08-17 | 2026-12-04T18:00 | 128 (25) | 0 |
| BTC/USDT | 4h | 20363 | 2017-08-17 | 2026-12-04T12:00 | 16 (8) | 0 |
| BTC/USDT | 1d | 3396 | 2017-08-17 | 2026-12-03T00:00 | 0 (0) | 0 |
| ETH/USDT | 5m | 976523 | 2017-08-17 | 2026-12-04T19:45 | 1715 (25) | 0 |
| ETH/USDT | 15m | 325514 | 2017-08-17 | 2026-12-04T19:30 | 565 (25) | 0 |
| ETH/USDT | 1h | 81391 | 2017-08-17 | 2026-12-04T18:00 | 128 (25) | 0 |
| ETH/USDT | 4h | 20363 | 2017-08-17 | 2026-12-04T12:00 | 16 (8) | 0 |
| ETH/USDT | 1d | 3396 | 2017-08-17 | 2026-12-03T00:00 | 0 (0) | 0 |

## How to read this report

- Every model prediction is walk-forward out-of-sample: trained on the previous 90 days only (weekly retrain in backtests).
- Entries execute at the next candle open after a closed-candle signal. Fees 0.15%/side include a spread + slippage allowance.
- `stop_loss` / `trailing_stop_loss` exits are the per-trade ATR stop. Freqtrade labels a stop set above the initial 3% backstop as 'trailing' even though it is fixed relative to the entry price.
- A run whose *Last entry* is long before the period end stopped trading because a risk halt requiring human review tripped (e.g. the 10% drawdown halt). That is the risk engine working. `*_diag_nohalt` rows relax only those human-reset halts to measure per-trade edge across all regimes. They are diagnostics and never a deployable configuration.
- Buy-and-hold bypasses the risk gate (benchmark only), so its drawdown is not comparable to the gated strategies.
- Sharpe/Sortino: daily mark-to-market returns, annualised with sqrt(365), risk-free rate 0. Strategies that are mostly in cash have small absolute returns, so compare expectancy and profit factor as well.
- Confidence intervals: circular block bootstrap (2000 resamples). Wide intervals mean the data cannot distinguish outcomes.

## Known limitations

- Spread/slippage is a fixed per-side allowance, so fast markets can be worse. The intra-candle order of high/low is unknown, so conservative rules are used.
- In backtests a rejected weekly candidate trades nothing that week. Live keeps the incumbent for up to 72h, so live trade frequency can differ.
- Two pairs on one exchange's data. Results may not transfer to other venues, pairs or future regimes.
- Paper trading (simulated fills) and live trading can differ materially from these backtests.

