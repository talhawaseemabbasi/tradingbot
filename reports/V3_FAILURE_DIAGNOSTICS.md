# V3 failure diagnostics — four promising V2 candidates

Source: cached V2 walk-forward OOS trades (2019-01 → 2025-06, research simulator, 0.15%/side + 0.05% stop slippage, 0.5% risk sizing). These are **development results, not validated performance**. No new hypothesis tests are run here; p-values are recomputed with more bootstrap draws only to remove the 1/2001 resolution floor.

## C_breakout@1h — status **FAIL**

- Gates passed: sample_size, profit_factor, cost_stress_2x, beats_random_entries, both_pairs_positive
- Gates failed: **holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe**
- Sample: 541 OOS trades (gate ≥ 200); lag-1 effective n ≈ 384; 0 of 13 walk-forward blocks abstained (no config with ≥ 30 profitable training trades)
- Expectancy 20.09 bp of equity/trade, 95% CI [8.48, 32.02] (block bootstrap, 10 000 draws); win rate 32.0%, PF 1.67, max DD 14.4%, net 183.5%
- Raw one-sided p: 0.0008 (10 000 draws; V2 used 2 000: 0.0014992503748125937); **Holm-adjusted (V2, m = 71): 0.082**; random-entry benchmark p 0.004975124378109453; deflated-Sharpe probability 1.3409428748676667e-33
- Trades needed for significance at m = 80 (80% power, observed mean/sd): ≈ 682 (at ~7.0 trades/month ≈ 8.1 years of data)

| Breakdown | Trades | Expectancy (bp) |
|---|---|---|
| pair BTC/USDT | 274 | 20.13 |
| pair ETH/USDT | 267 | 20.04 |
| regime bear | 88 | 7.00 |
| regime bull | 237 | 29.28 |
| regime sideways | 149 | 28.04 |
| regime stress | 67 | -12.93 |
| volatility high | 77 | -10.84 |
| volatility low | 170 | 29.85 |
| volatility normal | 294 | 22.54 |

Chronological: 2019: 93 tr, net 12.0%; 2020: 84 tr, net 61.8%; 2021: 75 tr, net 14.5%; 2022: 67 tr, net 1.9%; 2023: 98 tr, net 19.9%; 2024: 87 tr, net 13.2%; 2025: 37 tr, net -1.1%
Six-month blocks: 2019-01-01: 46 tr 14.6%; 2019-07-01: 47 tr -2.3%; 2020-01-01: 40 tr 19.5%; 2020-07-01: 44 tr 35.4%; 2021-01-01: 32 tr 11.4%; 2021-07-01: 43 tr 2.7%; 2022-01-01: 29 tr 1.4%; 2022-07-01: 38 tr 0.5%; 2023-01-01: 47 tr 22.5%; 2023-07-01: 51 tr -2.1%; 2024-01-01: 41 tr 12.1%; 2024-07-01: 46 tr 1.0%; 2025-01-01: 37 tr -1.1%

Concentration: top 1 trade = 8% of net profit, top 5 = 33%, top 10 = 57%, top 5% (27 trades) = 111%. Expectancy without top 5 trades 13.67 bp (PF 1.45); without top 5% -2.33 bp.

Cost sensitivity (all-in cost per side × multiplier of 0.15%):

| Cost × | Expectancy (bp) | PF | Net |
|---|---|---|---|
| x0.0 | 33.07 | 2.15 | 461.7% |
| x0.5 | 26.12 | 1.89 | 289.6% |
| x1.0 | 20.09 | 1.67 | 183.5% |
| x1.5 | 14.92 | 1.49 | 115.8% |
| x2.0 | 10.45 | 1.34 | 70.3% |
| x3.0 | 3.17 | 1.1 | 15.7% |

Break-even all-in cost per side: 0.561%.

Parameter sensitivity (each pre-registered grid point held FIXED over the whole OOS period — in-sample with respect to selection, shown only to judge smoothness):

| Config | Trades | Expectancy (bp) | PF | Net |
|---|---|---|---|---|
| `C_breakout_n_20_vz_min_0.5_stop_atr_2.0@1h` | 885 | 7.87 | 1.31 | 92.2% |
| `C_breakout_n_20_vz_min_0.5_stop_atr_3.0@1h` | 854 | 6.38 | 1.33 | 68.5% |
| `C_breakout_n_20_vz_min_1.5_stop_atr_2.0@1h` | 736 | 11.12 | 1.45 | 118.3% |
| `C_breakout_n_20_vz_min_1.5_stop_atr_3.0@1h` | 716 | 8.24 | 1.43 | 76.7% |
| `C_breakout_n_55_vz_min_0.5_stop_atr_2.0@1h` | 562 | 19.86 | 1.62 | 190.3% |
| `C_breakout_n_55_vz_min_0.5_stop_atr_3.0@1h` | 532 | 14.78 | 1.56 | 113.5% |
| `C_breakout_n_55_vz_min_1.5_stop_atr_2.0@1h` | 522 | 22.23 | 1.7 | 203.9% |
| `C_breakout_n_55_vz_min_1.5_stop_atr_3.0@1h` | 496 | 16.68 | 1.63 | 122.6% |

## C_breakout@4h — status **INCONCLUSIVE**

- Gates passed: profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive
- Gates failed: **sample_size, holm_significant_positive_expectancy, deflated_sharpe**
- Sample: 149 OOS trades (gate ≥ 200); lag-1 effective n ≈ 113; 1 of 13 walk-forward blocks abstained (no config with ≥ 30 profitable training trades)
- Expectancy 28.05 bp of equity/trade, 95% CI [11.41, 46.57] (block bootstrap, 10 000 draws); win rate 40.9%, PF 2.31, max DD 3.4%, net 50.3%
- Raw one-sided p: 0.0026 (10 000 draws; V2 used 2 000: 0.001999000499750125); **Holm-adjusted (V2, m = 71): 0.108**; random-entry benchmark p 0.029850746268656716; deflated-Sharpe probability 1.5854267901330277e-08
- Trades needed for significance at m = 80 (80% power, observed mean/sd): ≈ 289 (at ~2.1 trades/month ≈ 11.2 years of data)

| Breakdown | Trades | Expectancy (bp) |
|---|---|---|
| pair BTC/USDT | 77 | 33.66 |
| pair ETH/USDT | 72 | 22.05 |
| regime bear | 14 | 2.48 |
| regime bull | 76 | 28.64 |
| regime sideways | 54 | 40.52 |
| regime stress | 5 | -43.96 |
| volatility high | 33 | 6.45 |
| volatility low | 13 | 111.53 |
| volatility normal | 103 | 24.43 |

Chronological: 2019: 11 tr, net -2.1%; 2020: 30 tr, net 16.0%; 2021: 23 tr, net 6.5%; 2022: 16 tr, net 1.2%; 2023: 33 tr, net 11.5%; 2024: 24 tr, net 10.1%; 2025: 12 tr, net 0.1%
Six-month blocks: 2019-07-01: 11 tr -2.1%; 2020-01-01: 16 tr 4.3%; 2020-07-01: 16 tr 18.8%; 2021-01-01: 9 tr -2.1%; 2021-07-01: 12 tr 1.9%; 2022-01-01: 4 tr 0.5%; 2022-07-01: 12 tr 0.6%; 2023-01-01: 12 tr 12.1%; 2023-07-01: 21 tr -0.5%; 2024-01-01: 11 tr 5.8%; 2024-07-01: 13 tr 4.0%; 2025-01-01: 12 tr 0.1%

Concentration: top 1 trade = 16% of net profit, top 5 = 58%, top 10 = 89%, top 5% (7 trades) = 72%. Expectancy without top 5 trades 12.27 bp (PF 1.55); without top 5% 8.36 bp.

Cost sensitivity (all-in cost per side × multiplier of 0.15%):

| Cost × | Expectancy (bp) | PF | Net |
|---|---|---|---|
| x0.0 | 33.86 | 2.62 | 63.5% |
| x0.5 | 30.83 | 2.46 | 56.5% |
| x1.0 | 28.05 | 2.31 | 50.3% |
| x1.5 | 25.47 | 2.17 | 44.8% |
| x2.0 | 23.07 | 2.05 | 39.8% |
| x3.0 | 18.74 | 1.84 | 31.2% |

Break-even all-in cost per side: 1.478%.

Parameter sensitivity (each pre-registered grid point held FIXED over the whole OOS period — in-sample with respect to selection, shown only to judge smoothness):

| Config | Trades | Expectancy (bp) | PF | Net |
|---|---|---|---|---|
| `C_breakout_n_20_vz_min_0.5_stop_atr_2.0@4h` | 200 | 34.29 | 2.33 | 93.9% |
| `C_breakout_n_20_vz_min_0.5_stop_atr_3.0@4h` | 187 | 28.12 | 2.47 | 67.1% |
| `C_breakout_n_20_vz_min_1.5_stop_atr_2.0@4h` | 157 | 46.70 | 3.0 | 103.9% |
| `C_breakout_n_20_vz_min_1.5_stop_atr_3.0@4h` | 151 | 35.47 | 2.98 | 69.0% |
| `C_breakout_n_55_vz_min_0.5_stop_atr_2.0@4h` | 141 | 56.05 | 2.91 | 114.8% |
| `C_breakout_n_55_vz_min_0.5_stop_atr_3.0@4h` | 124 | 49.06 | 3.15 | 81.2% |
| `C_breakout_n_55_vz_min_1.5_stop_atr_2.0@4h` | 125 | 59.21 | 3.06 | 104.7% |
| `C_breakout_n_55_vz_min_1.5_stop_atr_3.0@4h` | 113 | 50.76 | 3.24 | 75.2% |

## ADAPTIVE@4h — status **FAIL**

- Gates passed: sample_size, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive
- Gates failed: **holm_significant_positive_expectancy, deflated_sharpe**
- Sample: 292 OOS trades (gate ≥ 200); lag-1 effective n ≈ 235; None of 13 walk-forward blocks abstained (no config with ≥ 30 profitable training trades)
- Expectancy 13.84 bp of equity/trade, 95% CI [2.75, 26.12] (block bootstrap, 10 000 draws); win rate 43.2%, PF 1.63, max DD 6.4%, net 47.9%
- Raw one-sided p: 0.0145 (10 000 draws; V2 used 2 000: 0.01249375312343828); **Holm-adjusted (V2, m = 71): 0.612**; random-entry benchmark p 0.004975124378109453; deflated-Sharpe probability 1.393958529581286e-21
- Trades needed for significance at m = 80 (80% power, observed mean/sd): ≈ 759 (at ~4.2 trades/month ≈ 15.1 years of data)

| Breakdown | Trades | Expectancy (bp) |
|---|---|---|
| pair BTC/USDT | 150 | 14.03 |
| pair ETH/USDT | 142 | 13.65 |
| regime bull | 214 | 12.22 |
| regime sideways | 78 | 18.29 |
| volatility high | 68 | 8.54 |
| volatility low | 59 | 26.84 |
| volatility normal | 165 | 11.38 |

Chronological: 2019: 4 tr, net 0.2%; 2020: 47 tr, net 10.5%; 2021: 74 tr, net 9.4%; 2022: 35 tr, net -2.3%; 2023: 60 tr, net 16.8%; 2024: 63 tr, net 4.3%; 2025: 9 tr, net 2.5%
Six-month blocks: 2019-07-01: 4 tr 0.2%; 2020-01-01: 24 tr 3.0%; 2020-07-01: 24 tr 7.5%; 2021-01-01: 37 tr 9.0%; 2021-07-01: 36 tr 0.2%; 2022-01-01: 13 tr 1.1%; 2022-07-01: 22 tr -3.4%; 2023-01-01: 37 tr 9.0%; 2023-07-01: 23 tr 7.2%; 2024-01-01: 35 tr 2.9%; 2024-07-01: 28 tr 1.3%; 2025-01-01: 9 tr 2.5%

Concentration: top 1 trade = 18% of net profit, top 5 = 63%, top 10 = 92%, top 5% (15 trades) = 111%. Expectancy without top 5 trades 5.15 bp (PF 1.23); without top 5% -1.67 bp.

Cost sensitivity (all-in cost per side × multiplier of 0.15%):

| Cost × | Expectancy (bp) | PF | Net |
|---|---|---|---|
| x0.0 | 19.69 | 1.92 | 74.9% |
| x0.5 | 16.62 | 1.77 | 60.1% |
| x1.0 | 13.84 | 1.63 | 47.9% |
| x1.5 | 11.32 | 1.51 | 37.6% |
| x2.0 | 9.02 | 1.4 | 28.8% |
| x3.0 | 4.94 | 1.21 | 14.5% |

Break-even all-in cost per side: 0.697%.

## D_momentum@4h — status **FAIL**

- Gates passed: sample_size, profit_factor, max_drawdown, cost_stress_2x, beats_random_entries, regime_stability, both_pairs_positive
- Gates failed: **holm_significant_positive_expectancy, deflated_sharpe**
- Sample: 255 OOS trades (gate ≥ 200); lag-1 effective n ≈ 181; 1 of 13 walk-forward blocks abstained (no config with ≥ 30 profitable training trades)
- Expectancy 11.45 bp of equity/trade, 95% CI [2.72, 20.61] (block bootstrap, 10 000 draws); win rate 47.5%, PF 1.62, max DD 4.4%, net 33.1%
- Raw one-sided p: 0.0089 (10 000 draws; V2 used 2 000: 0.00849575212393803); **Holm-adjusted (V2, m = 71): 0.442**; random-entry benchmark p 0.004975124378109453; deflated-Sharpe probability 1.1482593656770924e-13
- Trades needed for significance at m = 80 (80% power, observed mean/sd): ≈ 563 (at ~3.7 trades/month ≈ 12.8 years of data)

| Breakdown | Trades | Expectancy (bp) |
|---|---|---|
| pair BTC/USDT | 125 | 11.53 |
| pair ETH/USDT | 130 | 11.38 |
| regime bear | 5 | -20.78 |
| regime bull | 173 | 13.42 |
| regime sideways | 74 | 9.28 |
| regime stress | 3 | 4.95 |
| volatility high | 63 | 1.05 |
| volatility low | 52 | 20.78 |
| volatility normal | 140 | 12.67 |

Chronological: 2019: 6 tr, net 0.6%; 2020: 67 tr, net 20.2%; 2021: 63 tr, net 6.8%; 2022: 21 tr, net -3.2%; 2023: 48 tr, net 7.8%; 2024: 49 tr, net -1.7%; 2025: 1 tr, net 0.3%
Six-month blocks: 2019-07-01: 6 tr 0.6%; 2020-01-01: 33 tr 4.8%; 2020-07-01: 35 tr 14.9%; 2021-01-01: 34 tr 6.6%; 2021-07-01: 28 tr 0.1%; 2022-01-01: 9 tr -0.9%; 2022-07-01: 12 tr -2.2%; 2023-01-01: 29 tr 4.0%; 2023-07-01: 19 tr 3.6%; 2024-01-01: 27 tr -1.6%; 2024-07-01: 22 tr -0.1%; 2025-01-01: 1 tr 0.3%

Concentration: top 1 trade = 11% of net profit, top 5 = 48%, top 10 = 76%, top 5% (13 trades) = 91%. Expectancy without top 5 trades 6.05 bp (PF 1.32); without top 5% 1.09 bp.

Cost sensitivity (all-in cost per side × multiplier of 0.15%):

| Cost × | Expectancy (bp) | PF | Net |
|---|---|---|---|
| x0.0 | 17.45 | 1.99 | 54.9% |
| x0.5 | 14.29 | 1.79 | 43.0% |
| x1.0 | 11.45 | 1.62 | 33.1% |
| x1.5 | 8.88 | 1.48 | 24.8% |
| x2.0 | 6.54 | 1.34 | 17.6% |
| x3.0 | 2.43 | 1.12 | 6.0% |

Break-even all-in cost per side: 0.568%.

Parameter sensitivity (each pre-registered grid point held FIXED over the whole OOS period — in-sample with respect to selection, shown only to judge smoothness):

| Config | Trades | Expectancy (bp) | PF | Net |
|---|---|---|---|---|
| `D_momentum_roc_n_12_z_min_1.0_stop_atr_2.0@4h` | 302 | 10.73 | 1.58 | 37.4% |
| `D_momentum_roc_n_12_z_min_1.0_stop_atr_3.0@4h` | 300 | 7.16 | 1.52 | 23.5% |
| `D_momentum_roc_n_12_z_min_2.0_stop_atr_2.0@4h` | 124 | 9.81 | 1.51 | 12.6% |
| `D_momentum_roc_n_12_z_min_2.0_stop_atr_3.0@4h` | 122 | 8.39 | 1.59 | 10.6% |
| `D_momentum_roc_n_48_z_min_1.0_stop_atr_2.0@4h` | 156 | 33.67 | 2.2 | 66.5% |
| `D_momentum_roc_n_48_z_min_1.0_stop_atr_3.0@4h` | 144 | 22.21 | 1.96 | 36.7% |
| `D_momentum_roc_n_48_z_min_2.0_stop_atr_2.0@4h` | 67 | 39.62 | 2.48 | 29.6% |
| `D_momentum_roc_n_48_z_min_2.0_stop_atr_3.0@4h` | 61 | 38.98 | 3.1 | 26.4% |

