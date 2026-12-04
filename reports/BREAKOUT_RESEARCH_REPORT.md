# V3 breakout research report

Generated 2026-12-04T19:36:35.890426+00:00 by `scripts/research_v3.py report`. Protocol: `reports/V3_RESEARCH_PROTOCOL.md` (pre-registered in `config/research_v3.json`, commit be20688). Development period 2019-01-01 to 2025-06-01 (walk-forward OOS). **The locked holdout was not used.** All figures are simulated: historical backtests are not evidence of future profit.

## Verdict

| candidate | Holm p (m=77, larger raw p) | parity: entries matched | parity: mean ratio (FT/research) | parity gate | research status | Freqtrade status | **V3 status** |
|---|---|---|---|---|---|---|---|
| BO_V3@1h | 0.036 | 94.6% | 1.07 | PASS | FAIL | FAIL | **FAIL** |
| BO_V3@4h | 0.030 | 100.0% | 1.01 | PASS | INCONCLUSIVE | INCONCLUSIVE | **INCONCLUSIVE** |

Overall: **NO_V3_CANDIDATE_PASSED_DEVELOPMENT**. Stop rule applies: If no V3 candidate passes, optimisation stops; only prospective (forward) research continues. No further grid points, families or filters are added to the development data.

## Research simulator vs Freqtrade production path

| candidate | side | trades | expectancy (bp of equity/trade) | mean trade return | PF | max DD | raw p | DSR prob | failed gates |
|---|---|---|---|---|---|---|---|---|---|
| BO_V3@1h | research | 533 | 18.9 | 0.61% | 1.62 | 12.6% | 0.0005 | 5.17e-27 | max_drawdown, regime_stability, deflated_sharpe |
| | Freqtrade | 514 | 19.7 | 0.65% | 1.65 | 14.3% | 0.0006 | 7.64e-26 | max_drawdown, regime_stability, deflated_sharpe |
| BO_V3@4h | research | 143 | 45.0 | 2.67% | 2.77 | 3.7% | 0.0005 | 2.87e-06 | sample_size, deflated_sharpe |
| | Freqtrade | 143 | 45.3 | 2.69% | 2.80 | 3.6% | 0.0005 | 3.12e-06 | sample_size, deflated_sharpe |

Expectancy is the mean per-trade P&L as a fraction of equity at 0.5% risk sizing, in basis points. Mean trade return is the unsized net return per trade.

## Comparison with the V2 breakout candidates (same development period)

| candidate | trades | expectancy (bp) | raw p (10k) | Holm p (V2) | status (V2) |
|---|---|---|---|---|---|
| C_breakout@1h (V2) | 541 | 20.1 | 0.0008 | 0.082 | FAIL |
| C_breakout@4h (V2) | 149 | 28.0 | 0.003 | 0.108 | INCONCLUSIVE |

## BO_V3@1h: details

### Grid (full development history per config; this is the selection input, not OOS evidence)

| config | trades | expectancy (bp) | PF | trade Sharpe |
|---|---|---|---|---|
| n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 736 | 11.1 | 1.45 | 0.109 |
| n=20,exit=donchian_half,htf_trend=False,quality_filter=True | 189 | 4.9 | 1.19 | 0.050 |
| n=20,exit=donchian_half,htf_trend=True,quality_filter=False | 582 | 13.6 | 1.54 | 0.127 |
| n=20,exit=donchian_half,htf_trend=True,quality_filter=True | 171 | 3.8 | 1.14 | 0.039 |
| n=20,exit=trailing_3atr,htf_trend=False,quality_filter=False | 694 | 12.6 | 1.44 | 0.119 |
| n=20,exit=trailing_3atr,htf_trend=False,quality_filter=True | 186 | 3.7 | 1.12 | 0.042 |
| n=20,exit=trailing_3atr,htf_trend=True,quality_filter=False | 554 | 15.5 | 1.54 | 0.144 |
| n=20,exit=trailing_3atr,htf_trend=True,quality_filter=True | 169 | 2.5 | 1.08 | 0.028 |
| n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 522 | 22.2 | 1.70 | 0.162 |
| n=55,exit=donchian_half,htf_trend=False,quality_filter=True | 155 | 18.0 | 1.58 | 0.142 |
| n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 466 | 25.8 | 1.83 | 0.185 |
| n=55,exit=donchian_half,htf_trend=True,quality_filter=True | 148 | 17.7 | 1.57 | 0.141 |
| n=55,exit=trailing_3atr,htf_trend=False,quality_filter=False | 544 | 16.2 | 1.57 | 0.149 |
| n=55,exit=trailing_3atr,htf_trend=False,quality_filter=True | 162 | 7.7 | 1.26 | 0.082 |
| n=55,exit=trailing_3atr,htf_trend=True,quality_filter=False | 489 | 18.6 | 1.66 | 0.169 |
| n=55,exit=trailing_3atr,htf_trend=True,quality_filter=True | 155 | 6.9 | 1.24 | 0.077 |

### Walk-forward selection (config chosen on training data only, applied to the next block)

| block | selected | training score |
|---|---|---|
| 2019-01-01 | n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 0.895 |
| 2019-07-01 | n=20,exit=trailing_3atr,htf_trend=False,quality_filter=False | 1.658 |
| 2020-01-01 | n=55,exit=trailing_3atr,htf_trend=True,quality_filter=False | 1.681 |
| 2020-07-01 | n=20,exit=trailing_3atr,htf_trend=False,quality_filter=False | 2.768 |
| 2021-01-01 | n=20,exit=trailing_3atr,htf_trend=False,quality_filter=False | 3.901 |
| 2021-07-01 | n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 3.744 |
| 2022-01-01 | n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 3.780 |
| 2022-07-01 | n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 3.699 |
| 2023-01-01 | n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 3.687 |
| 2023-07-01 | n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 4.020 |
| 2024-01-01 | n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 4.053 |
| 2024-07-01 | n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 4.203 |
| 2025-01-01 | n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 4.094 |

### OOS breakdown (research simulator)

| regime (at signal) | trades | mean trade return |
|---|---|---|
| bear | 65 | 0.97% |
| bull | 250 | 0.53% |
| sideways | 156 | 1.01% |
| stress | 62 | -0.47% |

| pair | trades | expectancy (bp) |
|---|---|---|
| BTC/USDT | 268 | 22.7 |
| ETH/USDT | 265 | 15.0 |

| block | trades | net (sized) |
|---|---|---|
| 2019-01-01 | 49 | 19.04% |
| 2019-07-01 | 44 | 0.56% |
| 2020-01-01 | 41 | 17.50% |
| 2020-07-01 | 52 | 27.43% |
| 2021-01-01 | 40 | 2.80% |
| 2021-07-01 | 43 | 2.72% |
| 2022-01-01 | 29 | 1.36% |
| 2022-07-01 | 38 | 0.50% |
| 2023-01-01 | 42 | 21.98% |
| 2023-07-01 | 43 | 2.00% |
| 2024-01-01 | 37 | 8.91% |
| 2024-07-01 | 43 | -0.66% |
| 2025-01-01 | 32 | 1.02% |

Exit reasons: {'stop': 287, 'signal': 175, 'time': 71}. Cost stress: 2x costs 9.0 bp; +10 bp slippage/side 12.3 bp; 30 bp stop slippage 15.7 bp. Bootstrap 95% CI of expectancy: [8.3, 29.7] bp.

## BO_V3@4h: details

### Grid (full development history per config; this is the selection input, not OOS evidence)

| config | trades | expectancy (bp) | PF | trade Sharpe |
|---|---|---|---|---|
| n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 157 | 46.7 | 3.00 | 0.294 |
| n=20,exit=donchian_half,htf_trend=False,quality_filter=True | 147 | 38.0 | 2.62 | 0.283 |
| n=20,exit=donchian_half,htf_trend=True,quality_filter=False | 129 | 45.7 | 2.82 | 0.276 |
| n=20,exit=donchian_half,htf_trend=True,quality_filter=True | 124 | 34.0 | 2.34 | 0.250 |
| n=20,exit=trailing_3atr,htf_trend=False,quality_filter=False | 159 | 33.8 | 2.26 | 0.252 |
| n=20,exit=trailing_3atr,htf_trend=False,quality_filter=True | 148 | 27.9 | 2.01 | 0.226 |
| n=20,exit=trailing_3atr,htf_trend=True,quality_filter=False | 133 | 31.3 | 2.09 | 0.226 |
| n=20,exit=trailing_3atr,htf_trend=True,quality_filter=True | 127 | 24.0 | 1.82 | 0.192 |
| n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 125 | 59.2 | 3.06 | 0.310 |
| n=55,exit=donchian_half,htf_trend=False,quality_filter=True | 117 | 49.1 | 2.71 | 0.298 |
| n=55,exit=donchian_half,htf_trend=True,quality_filter=False | 109 | 58.7 | 2.91 | 0.295 |
| n=55,exit=donchian_half,htf_trend=True,quality_filter=True | 103 | 45.5 | 2.47 | 0.269 |
| n=55,exit=trailing_3atr,htf_trend=False,quality_filter=False | 132 | 38.3 | 2.51 | 0.278 |
| n=55,exit=trailing_3atr,htf_trend=False,quality_filter=True | 125 | 32.2 | 2.25 | 0.257 |
| n=55,exit=trailing_3atr,htf_trend=True,quality_filter=False | 117 | 34.2 | 2.22 | 0.241 |
| n=55,exit=trailing_3atr,htf_trend=True,quality_filter=True | 112 | 26.3 | 1.92 | 0.207 |

### Walk-forward selection (config chosen on training data only, applied to the next block)

| block | selected | training score |
|---|---|---|
| 2019-01-01 | none (abstain) | n/a |
| 2019-07-01 | n=20,exit=trailing_3atr,htf_trend=False,quality_filter=False | 0.607 |
| 2020-01-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 1.538 |
| 2020-07-01 | n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 2.279 |
| 2021-01-01 | n=55,exit=donchian_half,htf_trend=False,quality_filter=False | 2.688 |
| 2021-07-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 2.949 |
| 2022-01-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 2.949 |
| 2022-07-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 3.013 |
| 2023-01-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 3.036 |
| 2023-07-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 3.353 |
| 2024-01-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 3.434 |
| 2024-07-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 3.627 |
| 2025-01-01 | n=20,exit=donchian_half,htf_trend=False,quality_filter=False | 3.774 |

### OOS breakdown (research simulator)

| regime (at signal) | trades | mean trade return |
|---|---|---|
| bear | 13 | 1.55% |
| bull | 76 | 1.86% |
| sideways | 52 | 4.46% |
| stress | 2 | -5.82% |

| pair | trades | expectancy (bp) |
|---|---|---|
| BTC/USDT | 74 | 54.6 |
| ETH/USDT | 69 | 34.7 |

| block | trades | net (sized) |
|---|---|---|
| 2019-07-01 | 7 | -1.13% |
| 2020-01-01 | 13 | 6.74% |
| 2020-07-01 | 17 | 25.56% |
| 2021-01-01 | 8 | -1.70% |
| 2021-07-01 | 12 | 1.43% |
| 2022-01-01 | 4 | 0.99% |
| 2022-07-01 | 12 | 0.97% |
| 2023-01-01 | 12 | 18.25% |
| 2023-07-01 | 21 | 0.79% |
| 2024-01-01 | 11 | 9.43% |
| 2024-07-01 | 14 | 5.02% |
| 2025-01-01 | 12 | 1.10% |

Exit reasons: {'signal': 72, 'stop': 61, 'time': 10}. Cost stress: 2x costs 36.4 bp; +10 bp slippage/side 39.2 bp; 30 bp stop slippage 43.7 bp. Bootstrap 95% CI of expectancy: [20.3, 71.4] bp.

## Interpretation

* How often walk-forward selection chose the V3 additions: BO_V3@1h: higher-timeframe trend filter in 6/13 selected blocks, quality filter 0/13, trailing exit 4/13; BO_V3@4h: higher-timeframe trend filter in 0/12 selected blocks, quality filter 0/12, trailing exit 1/12. The quality filter was never chosen, and on 4h the plain Donchian rule dominated.
* BO_V3@4h shows the strongest evidence so far (Holm-significant after 77 tests on both evaluation paths, PF about 2.8, drawdown under 4%). However, it has only 143 trades in 6.4 years and its per-trade Sharpe (0.27) is far below the deflated-Sharpe benchmark (0.53 after 301 trials). Its fixed settings (volume z 1.5, 2 x ATR stop) were also informed by V2 results on the same development data, which cumulative Holm only partly accounts for. It stays INCONCLUSIVE.
* Passing requires every gate on both evaluation paths. A candidate that is profitable on average but fails the drawdown, sample-size, Holm, DSR or stability gates is **not** validated. No gate was changed after seeing these results.
* Per the stop rule, no further grid points, families or filters are tried on the development data. Evidence can now only come from prospective (forward) experiments (`reports/FORWARD_EXPERIMENTS.md`).
