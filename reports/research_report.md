# TradeMind AI - Research Report

Generated 2026-12-03T21:19:17.823524+00:00 from actual Freqtrade backtest exports. Nothing here is a forecast.
Profitability is an unproven hypothesis; a backtest - even a good one - does not establish future profit.

## Development period (20220101 -> 20250601, identical dates and starting balance 100 USDT for every row)

| Run | Trades | Win% | Avg win | Avg loss | Expectancy/trade | Profit factor | Net return | Max DD (MTM) | Sharpe (daily, ann.) | Sortino | Exposure | Turnover/yr | Fees paid | Last entry |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cash | 0 | n/a | n/a | n/a | n/a | n/a | 0.00% | 0.00% | n/a | n/a | 0.0% | n/a | 0.00 | - |
| buy_and_hold | 2 | 50.0% | 61.51 | -15.72 | 46.668% | 3.91 | 45.79% | 68.79% | 0.47 | 0.67 | 100.0% | 0.7 | 0.36 | 2022-01-01 |
| random | 104 | 26.9% | 0.38 | -0.25 | -0.215% | 0.56 | -8.49% | 10.06% | -1.27 | -1.56 | 0.4% | 23.8 | 11.26 | 2022-07-28 |
| ema | 75 | 25.3% | 0.27 | -0.27 | -0.403% | 0.34 | -9.97% | 10.12% | -1.64 | -1.85 | 0.3% | 17.7 | 8.23 | 2022-07-29 |
| lgbm | 39 | 35.9% | 0.17 | -0.25 | -0.315% | 0.39 | -3.73% | 4.17% | -1.19 | -1.36 | 0.2% | 8.0 | 4.03 | 2025-05-21 |

Fees: base runs use 0.15% per side (0.10% taker + 0.02% half-spread + 0.03% slippage); *_stress_fee runs use 0.30% per side. lgbm_missed_fills randomly drops 10% of approved entries. Averages are in USDT.

### Regime breakdown (BTC 30-day trend/volatility at trade entry)

| Run | bull | bear | sideways | high_vol | unknown |
|---|---|---|---|---|---|
| random | 36 tr, -0.146% | 6 tr, -0.413% | 43 tr, -0.207% | 19 tr, -0.301% | - |
| ema | 23 tr, -0.595% | 6 tr, -0.879% | 31 tr, -0.160% | 15 tr, -0.420% | - |
| lgbm | 32 tr, -0.263% | - | 7 tr, -0.551% | - | - |

### Uncertainty (circular block bootstrap, 95% intervals)

| Run | Net return CI | Sharpe CI | Expectancy/trade CI |
|---|---|---|---|
| buy_and_hold | 43.06% [-82.35%, 1004.29%] | 0.47 [-0.62, 1.56] | insufficient data |
| random | -8.49% [-14.90%, -2.70%] | -1.27 [-2.29, -0.41] | -0.21% [-0.36%, -0.06%] |
| ema | -9.97% [-16.92%, -3.55%] | -1.64 [-2.54, -0.71] | -0.40% [-0.57%, -0.18%] |
| lgbm | -3.73% [-7.70%, -0.22%] | -1.19 [-2.12, -0.09] | -0.31% [-0.47%, -0.15%] |

### By calendar year (net profit USDT, trades)

- ema: 2022: -9.97 (75)
- lgbm: 2022: -0.71 (5), 2023: -0.14 (3), 2024: -2.93 (29), 2025: 0.04 (2)

## Preregistered research gates (candidate: LightGBM model)

**Overall: FAIL**

| Gate | Status | Observed | Threshold |
|---|---|---|---|
| sample_size | INCONCLUSIVE | 39 | >= 100 closed OOS trades |
| positive_net_expectancy | FAIL | -0.00315 | > 0 (net of costs) |
| expectancy_ci_excludes_zero | INCONCLUSIVE | -0.00467 | 95% block-bootstrap lower bound > 0 |
| profit_factor | INCONCLUSIVE | 0.39316 | >= 1.5 |
| max_drawdown | PASS | 0.04169 | <= 0.1 |
| cost_stress | INCONCLUSIVE | None | > 0 at stressed costs |
| regime_stability | INCONCLUSIVE | {'bull': 32, 'sideways': 7} | >= 3 regimes with enough trades |
| no_lookahead_bias | INCONCLUSIVE | None | 0 biased signals/columns |
| tests_pass | INCONCLUSIVE | None | 0 failing critical tests |
| holdout_uncontaminated | PASS | False | holdout evaluated with a single config |

- Gates are preregistered thresholds, not forecasts. PASS does not imply future profit.
- System remains PAPER-ONLY. Do not tune parameters to pass gates.
- Locked holdout has not been evaluated yet; gates use development walk-forward OOS only.

### Lookahead / recursive analysis

- lookahead/recursive analysis not run

## Model governance (every weekly candidate, from the model registry)

| Period / model | Candidates | Promoted | Rejected | Mean eval IC | Share IC > 0 | Top rejection reasons |
|---|---|---|---|---|---|---|
| development / lgbm | 358 | 119 | 239 | 0.0449 | 73% | mae_worse_than_naive (144), worse_than_incumbent (121), ic_below_min (95), signals_lose_on_eval_window (74) |

IC = Spearman rank correlation between the candidate's predictions and realised labels on its own purged 7-day evaluation window (never used for fitting). Rejected candidates trade nothing in backtests.

## Data quality (reports/data_manifest.json)

Exchange: binance (public OHLCV, research source only). All files OK: True.

| Pair | TF | Rows | From | To | Missing candles (gaps) | Duplicates |
|---|---|---|---|---|---|---|
| BTC/USDT | 15m | 187252 | 2021-08-01 | 2026-12-03T20:30 | 31 (3) | 0 |
| BTC/USDT | 1h | 46813 | 2021-08-01 | 2026-12-03T19:00 | 7 (3) | 0 |
| BTC/USDT | 4h | 11705 | 2021-08-01 | 2026-12-03T16:00 | 0 (0) | 0 |
| ETH/USDT | 15m | 187252 | 2021-08-01 | 2026-12-03T20:30 | 31 (3) | 0 |
| ETH/USDT | 1h | 46813 | 2021-08-01 | 2026-12-03T19:00 | 7 (3) | 0 |
| ETH/USDT | 4h | 11705 | 2021-08-01 | 2026-12-03T16:00 | 0 (0) | 0 |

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

