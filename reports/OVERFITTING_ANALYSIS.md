# Overfitting and selection-bias analysis (V2)

## Multiple comparisons

- 71 strategy candidates were tested on the same development period. A raw p-value of 0.001 becomes ≈ 0.071 after Holm correction for the most significant candidate.
- The deflated Sharpe ratio counts 263 trials (every grid configuration + every candidate).
- The locked holdout (2025-06-01 → latest) was **not** opened: no candidate passed every development gate.

| Candidate | Trades | raw bootstrap p | Holm p | Trade Sharpe | SR0 (expected max of noise) | DSR prob |
|---|---|---|---|---|---|---|
| C_breakout@1h | 541 | 0.0015 | 0.082 | 0.156 | 0.568 | 0.000 |
| C_breakout@1h+gated | 460 | 0.0020 | 0.108 | 0.157 | 0.568 | 0.000 |
| C_breakout@4h | 149 | 0.0020 | 0.108 | 0.239 | 0.568 | 0.000 |
| D_momentum@4h | 255 | 0.0085 | 0.442 | 0.172 | 0.568 | 0.000 |
| F2_unfiltered@4h | 400 | 0.0085 | 0.442 | 0.154 | 0.568 | 0.000 |
| ADAPTIVE@1h | 612 | 0.0115 | 0.575 | 0.116 | 0.568 | 0.000 |
| ADAPTIVE@4h | 292 | 0.0125 | 0.612 | 0.148 | 0.568 | 0.000 |
| C_breakout@4h+gated | 92 | 0.0140 | 0.672 | 0.230 | 0.568 | 0.000 |
| D_momentum@4h+gated | 227 | 0.0170 | 0.799 | 0.148 | 0.568 | 0.000 |
| ADAPTIVE@15m | 1687 | 0.7756 | 1.000 | -0.020 | 0.568 | 0.000 |
| ADAPTIVE@1d | 24 | 0.5727 | 1.000 | -0.038 | 0.568 | 0.002 |
| A_trend@15m+gated | 149 | 0.9075 | 1.000 | -0.091 | 0.568 | 0.000 |

## Parameter-selection stability (walk-forward)

How often the training-window selection changed configuration between consecutive 6-month blocks (frequent switching = unstable, likely noise).

| Candidate | Blocks traded | Distinct configs | Switches | Most selected |
|---|---|---|---|---|
| A_trend@15m | 4 | 2 | 1 | `ema=(20, 50),adx_min=20,stop_atr=3.0` (2×) |
| A_trend@1d | 0 | 0 | 0 | (abstained in every block) |
| A_trend@1h | 12 | 4 | 4 | `ema=(20, 50),adx_min=20,stop_atr=3.0` (8×) |
| A_trend@4h | 4 | 2 | 1 | `ema=(10, 30),adx_min=20,stop_atr=2.0` (2×) |
| B_mean_reversion@15m | 3 | 2 | 1 | `rsi_low=25,bb_std=2.0,stop_atr=2.5,regime_filter=uptrend_close_gt_ema200` (2×) |
| B_mean_reversion@1d | 0 | 0 | 0 | (abstained in every block) |
| B_mean_reversion@1h | 0 | 0 | 0 | (abstained in every block) |
| B_mean_reversion@4h | 0 | 0 | 0 | (abstained in every block) |
| C_breakout@15m | 12 | 1 | 0 | `n=55,vz_min=1.5,stop_atr=3.0` (12×) |
| C_breakout@1d | 0 | 0 | 0 | (abstained in every block) |
| C_breakout@1h | 13 | 4 | 3 | `n=55,vz_min=1.5,stop_atr=2.0` (9×) |
| C_breakout@4h | 12 | 4 | 3 | `n=20,vz_min=1.5,stop_atr=3.0` (8×) |
| D_momentum@15m | 12 | 1 | 0 | `roc_n=48,z_min=2.0,stop_atr=3.0` (12×) |
| D_momentum@1d | 7 | 1 | 0 | `roc_n=12,z_min=1.0,stop_atr=3.0` (7×) |
| D_momentum@1h | 12 | 4 | 5 | `roc_n=48,z_min=1.0,stop_atr=3.0` (5×) |
| D_momentum@4h | 12 | 3 | 2 | `roc_n=12,z_min=1.0,stop_atr=2.0` (10×) |
| E_pullback@15m | 2 | 2 | 1 | `rsi_pb=40,tp_r=2.5,stop_atr=1.5` (1×) |
| E_pullback@1d | 1 | 1 | 0 | `rsi_pb=50,tp_r=2.5,stop_atr=2.5` (1×) |
| E_pullback@1h | 10 | 2 | 1 | `rsi_pb=40,tp_r=2.5,stop_atr=1.5` (6×) |
| E_pullback@4h | 9 | 3 | 4 | `rsi_pb=50,tp_r=1.5,stop_atr=2.5` (4×) |

## Predictive-signal study (does any model forecast forward returns out of sample?)

Spearman IC between predictions and realised forward log-returns, per 6-month OOS block (13 blocks). p-value: one-sided t-test of mean IC > 0; Holm across all cells. Cost hurdle: mean realised return of predictions above the round-trip cost, minus that cost.

| Model | TF | Horizon | Mean IC | t | p | Holm p | Share blocks IC>0 | Rows above cost hurdle | Net mean above hurdle |
|---|---|---|---|---|---|---|---|---|---|
| lightgbm | 4h | 1 | 0.0337 | 5.40 | 0.0001 | 0.003 | 85% | 2309 | -0.120% |
| lightgbm | 1h | 16 | 0.0454 | 4.49 | 0.0004 | 0.011 | 85% | 26369 | 0.005% |
| ridge | 4h | 1 | 0.0315 | 3.93 | 0.0010 | 0.030 | 92% | 2094 | -0.050% |
| lightgbm | 1h | 8 | 0.0283 | 3.37 | 0.0028 | 0.081 | 85% | 10725 | -0.006% |
| ridge | 1h | 8 | 0.0360 | 3.35 | 0.0029 | 0.082 | 77% | 18452 | -0.029% |
| lightgbm | 4h | 4 | 0.0427 | 3.24 | 0.0035 | 0.096 | 85% | 7811 | -0.014% |
| lightgbm | 1h | 4 | 0.0167 | 2.78 | 0.0083 | 0.216 | 77% | 4636 | -0.061% |
| ridge | 1h | 16 | 0.0376 | 2.76 | 0.0086 | 0.216 | 69% | 27792 | 0.032% |
| ridge | 1h | 4 | 0.0209 | 2.36 | 0.0181 | 0.436 | 77% | 7009 | -0.080% |
| lightgbm | 5m | 8 | 0.0067 | 2.25 | 0.0221 | 0.507 | 77% | 6506 | -0.010% |
| lightgbm | 15m | 8 | 0.0105 | 2.06 | 0.0310 | 0.681 | 77% | 5986 | 0.084% |
| ridge | 4h | 4 | 0.0255 | 1.82 | 0.0470 | 0.987 | 77% | 7572 | -0.067% |
| lightgbm | 1h | 1 | 0.0120 | 1.71 | 0.0564 | 1.000 | 85% | 1324 | -0.201% |
| lightgbm | 4h | 8 | 0.0245 | 1.68 | 0.0595 | 1.000 | 85% | 10840 | -0.062% |
| lightgbm | 15m | 16 | 0.0125 | 1.54 | 0.0749 | 1.000 | 62% | 12256 | 0.092% |
| lightgbm | 5m | 16 | 0.0113 | 1.35 | 0.1011 | 1.000 | 62% | 10177 | 0.028% |
| ridge | 1h | 1 | 0.0080 | 1.14 | 0.1381 | 1.000 | 69% | 475 | 0.144% |
| ridge | 15m | 16 | 0.0125 | 1.01 | 0.1655 | 1.000 | 62% | 18416 | -0.067% |
| ridge | 4h | 8 | 0.0179 | 1.00 | 0.1679 | 1.000 | 62% | 9966 | -0.091% |
| lightgbm | 5m | 4 | 0.0066 | 0.79 | 0.2229 | 1.000 | 62% | 3566 | 0.051% |
| lightgbm | 15m | 4 | 0.0030 | 0.71 | 0.2449 | 1.000 | 46% | 3500 | 0.045% |
| lightgbm | 5m | 1 | 0.0020 | 0.23 | 0.4118 | 1.000 | 54% | 916 | -0.182% |
| lightgbm | 4h | 16 | 0.0011 | 0.05 | 0.4824 | 1.000 | 54% | 12680 | -0.047% |
| ridge | 5m | 16 | -0.0003 | -0.05 | 0.5197 | 1.000 | 46% | 7893 | 0.129% |
| ridge | 4h | 16 | -0.0024 | -0.08 | 0.5327 | 1.000 | 62% | 11761 | 0.095% |
| ridge | 15m | 8 | -0.0019 | -0.20 | 0.5791 | 1.000 | 54% | 5008 | 0.039% |
| ridge | 5m | 1 | -0.0013 | -0.25 | 0.5959 | 1.000 | 46% | 260 | -0.122% |
| lightgbm | 15m | 1 | -0.0045 | -0.66 | 0.7383 | 1.000 | 54% | 965 | -0.022% |
| ridge | 15m | 4 | -0.0066 | -0.86 | 0.7959 | 1.000 | 38% | 1991 | 0.105% |
| ridge | 15m | 1 | -0.0077 | -1.06 | 0.8443 | 1.000 | 23% | 266 | 0.379% |
| ridge | 5m | 4 | -0.0086 | -1.43 | 0.9111 | 1.000 | 23% | 1189 | 0.033% |
| ridge | 5m | 8 | -0.0084 | -1.55 | 0.9267 | 1.000 | 31% | 2984 | 0.006% |

Cells significant after Holm (p < 0.05): **lightgbm|1h|h16, ridge|4h|h1, lightgbm|4h|h1**. Pre-registered rule: neural networks (LSTM/GRU) are only evaluated if a simple model shows a significant signal that also clears costs.

## Machine-learning calibration and AI contribution (meta-labelling F2, OOS folds)

| Candidate | Accepted trades | Expectancy (bp eq.) | Same candidates, no ML (bp eq.) | Mean AUC | Brier skill vs base rate |
|---|---|---|---|---|---|
| F2_lightgbm@15m | 235 | -4.28 | -9.81 | 0.537 | -0.011 |
| F2_lightgbm@1h | 848 | 0.55 | 1.99 | 0.523 | -0.064 |
| F2_lightgbm@4h | 51 | -4.37 | 15.37 | 0.589 | -0.069 |
| F2_logistic@15m | 570 | -6.08 | -9.81 | 0.558 | -0.004 |
| F2_logistic@1h | 767 | 3.32 | 1.99 | 0.550 | -0.039 |
| F2_logistic@4h | 46 | -1.36 | 15.37 | 0.500 | 0.060 |
| F2_random_forest@15m | 424 | -9.39 | -9.81 | 0.550 | -0.012 |
| F2_random_forest@1h | 661 | 2.79 | 1.99 | 0.554 | -0.051 |
| F2_random_forest@4h | 47 | -2.13 | 15.37 | 0.540 | -0.137 |
| F2_xgboost@15m | 304 | -2.48 | -9.81 | 0.541 | -0.009 |
| F2_xgboost@1h | 655 | -2.57 | 1.99 | 0.546 | -0.055 |
| F2_xgboost@4h | 48 | -4.90 | 15.37 | 0.568 | -0.100 |

AUC 0.5 = no discrimination. Brier skill < 0 means the calibrated probabilities were worse than always predicting the training base rate.

## Feature analysis (diagnostic, LightGBM meta-labelling @15m)

- Importance-rank stability across folds (mean pairwise Spearman): **0.874**
- Highly correlated feature pairs (|ρ| > 0.9, early-period data): 5 (each training fold drops the later feature of any pair with |ρ| > 0.95)
- Top features by mean gain share: `f_htf_adx` 0.052, `f_rvol_ratio` 0.047, `f_adx_14` 0.045, `f_btc_close_ema200` 0.044, `f_dist_high_100` 0.040, `f_htf_ret_4` 0.039, `f_vol_chg_4` 0.038, `f_btc_ret_16` 0.037, `f_vol_z_50` 0.036, `f_atr_pct_14` 0.035

| Ablation | Mean AUC | Brier skill | Accepted | Accepted expectancy (bp eq.) |
|---|---|---|---|---|
| full | 0.537 | -0.011 | 235 | -4.28 |
| without_returns | 0.536 | -0.015 | 369 | -6.74 |
| without_trend | 0.537 | -0.011 | 462 | -5.87 |
| without_oscillators | 0.544 | -0.006 | 425 | -6.34 |
| without_volatility | 0.539 | -0.010 | 257 | -4.28 |
| without_volume | 0.541 | -0.011 | 334 | -2.72 |
| without_structure | 0.534 | -0.005 | 294 | -2.80 |
| without_htf | 0.538 | -0.012 | 301 | -6.09 |
| without_btc | 0.540 | -0.010 | 347 | -2.73 |

