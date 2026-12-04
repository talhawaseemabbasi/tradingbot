# V3 portfolio research report

Generated 2026-12-04T19:36:35.891125+00:00 by `scripts/research_v3.py report`. Pre-registered portfolios (config/research_v3.json). Development period 2019-01-01 to 2025-06-01, walk-forward OOS trades of each member. **The holdout was not used.** Simulated results only.

## Verdict

| candidate | Holm p (m=77, larger raw p) | parity: entries matched | parity: mean ratio (FT/research) | parity gate | research status | Freqtrade status | **V3 status** |
|---|---|---|---|---|---|---|---|
| PORT_EQ_RISK | 0.165 | 93.4% | 0.98 | PASS | FAIL | FAIL | **FAIL** |
| PORT_4H | 0.286 | 92.0% | 1.14 | PASS | FAIL | FAIL | **FAIL** |
| PORT_V3 | 0.077 | 92.1% | 1.39 | PASS | FAIL | FAIL | **FAIL** |
| PORT_EQ_RISK_RELMOM | 0.535 | 91.2% | 1.12 | PASS | FAIL | FAIL | **FAIL** |

## Research vs Freqtrade

| candidate | side | trades | expectancy (bp of equity/trade) | mean trade return | PF | max DD | raw p | DSR prob | failed gates |
|---|---|---|---|---|---|---|---|---|---|
| PORT_EQ_RISK | research | 587 | 17.9 | 0.75% | 1.65 | 14.1% | 0.002 | 5.06e-31 | holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe |
| | Freqtrade | 567 | 16.2 | 0.73% | 1.60 | 12.5% | 0.003 | 1.22e-29 | holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe |
| PORT_4H | research | 286 | 15.8 | 1.20% | 1.85 | 4.1% | 0.003 | 1.59e-14 | holm_significant_positive_expectancy, deflated_sharpe |
| | Freqtrade | 274 | 16.4 | 1.36% | 1.86 | 4.3% | 0.005 | 5.11e-14 | holm_significant_positive_expectancy, deflated_sharpe |
| PORT_V3 | research | 529 | 17.9 | 0.61% | 1.59 | 13.0% | 0.001 | 3.44e-27 | holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe |
| | Freqtrade | 501 | 21.8 | 0.84% | 1.74 | 12.3% | 0.0005 | 5.19e-24 | holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe |
| PORT_EQ_RISK_RELMOM | research | 397 | 13.0 | 0.62% | 1.49 | 14.2% | 0.010 | 3.5e-21 | holm_significant_positive_expectancy, profit_factor, max_drawdown, regime_stability, deflated_sharpe |
| | Freqtrade | 432 | 15.0 | 0.69% | 1.57 | 10.5% | 0.002 | 1.27e-21 | holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe |

## PORT_EQ_RISK

Members (priority order): C_breakout@4h, D_momentum@4h, C_breakout@1h. Trades offered by members: {'C_breakout@4h': 149, 'D_momentum@4h': 255, 'C_breakout@1h': 541}; taken after conflicts/limits: {'C_breakout@1h': 460, 'D_momentum@4h': 103, 'C_breakout@4h': 24}.

Daily P&L correlation between members (days with any P&L):

| | C_breakout@4h | D_momentum@4h | C_breakout@1h |
|---|---|---|---|
| C_breakout@4h | 1.00 | -0.04 | -0.00 |
| D_momentum@4h | -0.04 | 1.00 | 0.02 |
| C_breakout@1h | -0.00 | 0.02 | 1.00 |

Share of a member's trades overlapping a same-pair trade of another member: {'C_breakout@4h|D_momentum@4h': 0.6040268456375839, 'C_breakout@4h|C_breakout@1h': 0.9865771812080537, 'D_momentum@4h|C_breakout@1h': 0.796078431372549}

Combined: 587 trades, expectancy 17.9 bp/trade, PF 1.65, max DD 14.1%, net 175.0% over 6.4 years (annualised 17.1%), average capital per trade 21.0%, pair-time exposure 24.3%, cost drag 37.0% of equity.

Random-entry benchmark: count-weighted member-wise random entries (approximation; cross-member pair conflicts ignored).

Account-size simulation (production limits incl. cooldown and daily loss; exchange minimum 5 USDT; lot rounding; no drawdown halt so the full path is visible):

| start USDT | final equity | net | trades taken | skipped (reason: count) | max DD |
|---|---|---|---|---|---|
| 50 | 143.50 | 187.0% | 563 | {'below_min_notional': 9, 'cooldown': 15} | 11.7% |
| 100 | 282.55 | 182.5% | 572 | {'cooldown': 15} | 11.7% |
| 250 | 706.64 | 182.7% | 572 | {'cooldown': 15} | 11.8% |
| 500 | 1413.76 | 182.8% | 572 | {'cooldown': 15} | 11.8% |
| 1000 | 2828.15 | 182.8% | 572 | {'cooldown': 15} | 11.8% |
| 5000 | 14141.00 | 182.8% | 572 | {'cooldown': 15} | 11.8% |

OOS breakdown:

| regime (at signal) | trades | mean trade return |
|---|---|---|
| bear | 91 | 0.53% |
| bull | 256 | 1.27% |
| sideways | 172 | 0.80% |
| stress | 68 | -1.06% |

| pair | trades | expectancy (bp) |
|---|---|---|
| BTC/USDT | 290 | 20.2 |
| ETH/USDT | 297 | 15.7 |

| block | trades | net (sized) |
|---|---|---|
| 2019-01-01 | 46 | 14.64% |
| 2019-07-01 | 46 | -1.16% |
| 2020-01-01 | 51 | 13.83% |
| 2020-07-01 | 48 | 38.66% |
| 2021-01-01 | 41 | 13.91% |
| 2021-07-01 | 52 | 1.32% |
| 2022-01-01 | 33 | -1.60% |
| 2022-07-01 | 41 | 0.10% |
| 2023-01-01 | 50 | 22.40% |
| 2023-07-01 | 51 | -1.58% |
| 2024-01-01 | 47 | 11.75% |
| 2024-07-01 | 46 | 4.91% |
| 2025-01-01 | 35 | -4.26% |

Exit reasons: {'stop': 269, 'signal': 194, 'time': 124}. Cost stress: 2x costs 9.5 bp; +10 bp slippage/side 12.4 bp; 30 bp stop slippage 15.4 bp. Bootstrap 95% CI of expectancy: [6.8, 29.5] bp.

## PORT_4H

Members (priority order): C_breakout@4h, D_momentum@4h. Trades offered by members: {'C_breakout@4h': 149, 'D_momentum@4h': 255}; taken after conflicts/limits: {'D_momentum@4h': 174, 'C_breakout@4h': 112}.

Daily P&L correlation between members (days with any P&L):

| | C_breakout@4h | D_momentum@4h |
|---|---|---|
| C_breakout@4h | 1.00 | -0.05 |
| D_momentum@4h | -0.05 | 1.00 |

Share of a member's trades overlapping a same-pair trade of another member: {'C_breakout@4h|D_momentum@4h': 0.6040268456375839}

Combined: 286 trades, expectancy 15.8 bp/trade, PF 1.85, max DD 4.1%, net 55.6% over 6.4 years (annualised 7.1%), average capital per trade 11.6%, pair-time exposure 19.7%, cost drag 9.9% of equity.

Random-entry benchmark: count-weighted member-wise random entries (approximation; cross-member pair conflicts ignored).

Account-size simulation (production limits incl. cooldown and daily loss; exchange minimum 5 USDT; lot rounding; no drawdown halt so the full path is visible):

| start USDT | final equity | net | trades taken | skipped (reason: count) | max DD |
|---|---|---|---|---|---|
| 50 | 75.21 | 50.4% | 211 | {'below_min_notional': 74, 'cooldown': 1} | 3.8% |
| 100 | 154.48 | 54.5% | 285 | {'cooldown': 1} | 4.0% |
| 250 | 386.46 | 54.6% | 285 | {'cooldown': 1} | 4.0% |
| 500 | 772.99 | 54.6% | 285 | {'cooldown': 1} | 4.1% |
| 1000 | 1546.54 | 54.7% | 285 | {'cooldown': 1} | 4.1% |
| 5000 | 7733.11 | 54.7% | 285 | {'cooldown': 1} | 4.1% |

OOS breakdown:

| regime (at signal) | trades | mean trade return |
|---|---|---|
| bear | 19 | 0.30% |
| bull | 152 | 1.23% |
| sideways | 107 | 1.70% |
| stress | 8 | -3.88% |

| pair | trades | expectancy (bp) |
|---|---|---|
| BTC/USDT | 140 | 17.8 |
| ETH/USDT | 146 | 13.9 |

| block | trades | net (sized) |
|---|---|---|
| 2019-07-01 | 14 | -0.01% |
| 2020-01-01 | 31 | 4.36% |
| 2020-07-01 | 35 | 14.74% |
| 2021-01-01 | 33 | 6.52% |
| 2021-07-01 | 29 | 1.52% |
| 2022-01-01 | 10 | -0.23% |
| 2022-07-01 | 18 | -0.11% |
| 2023-01-01 | 27 | 11.34% |
| 2023-07-01 | 26 | 2.25% |
| 2024-01-01 | 30 | 3.38% |
| 2024-07-01 | 21 | 2.36% |
| 2025-01-01 | 12 | 0.10% |

Exit reasons: {'signal': 130, 'time': 90, 'stop': 66}. Cost stress: 2x costs 11.1 bp; +10 bp slippage/side 12.7 bp; 30 bp stop slippage 15.2 bp. Bootstrap 95% CI of expectancy: [5.4, 27.5] bp.

## PORT_V3

Members (priority order): BO_V3@4h, BO_V3@1h. Trades offered by members: {'BO_V3@4h': 143, 'BO_V3@1h': 533}; taken after conflicts/limits: {'BO_V3@1h': 495, 'BO_V3@4h': 34}.

Daily P&L correlation between members (days with any P&L):

| | BO_V3@4h | BO_V3@1h |
|---|---|---|
| BO_V3@4h | 1.00 | -0.02 |
| BO_V3@1h | -0.02 | 1.00 |

Share of a member's trades overlapping a same-pair trade of another member: {'BO_V3@4h|BO_V3@1h': 0.9370629370629371}

Combined: 529 trades, expectancy 17.9 bp/trade, PF 1.59, max DD 13.0%, net 148.0% over 6.4 years (annualised 15.2%), average capital per trade 23.6%, pair-time exposure 20.7%, cost drag 37.5% of equity.

Random-entry benchmark: count-weighted member-wise random entries (approximation; cross-member pair conflicts ignored).

Account-size simulation (production limits incl. cooldown and daily loss; exchange minimum 5 USDT; lot rounding; no drawdown halt so the full path is visible):

| start USDT | final equity | net | trades taken | skipped (reason: count) | max DD |
|---|---|---|---|---|---|
| 50 | 120.73 | 141.5% | 511 | {'cooldown': 18} | 14.8% |
| 100 | 241.38 | 141.4% | 511 | {'cooldown': 18} | 14.9% |
| 250 | 603.51 | 141.4% | 511 | {'cooldown': 18} | 14.9% |
| 500 | 1206.83 | 141.4% | 511 | {'cooldown': 18} | 14.9% |
| 1000 | 2413.73 | 141.4% | 511 | {'cooldown': 18} | 14.9% |
| 5000 | 12068.79 | 141.4% | 511 | {'cooldown': 18} | 14.9% |

OOS breakdown:

| regime (at signal) | trades | mean trade return |
|---|---|---|
| bear | 68 | 0.82% |
| bull | 240 | 0.54% |
| sideways | 158 | 1.09% |
| stress | 63 | -0.61% |

| pair | trades | expectancy (bp) |
|---|---|---|
| BTC/USDT | 268 | 21.6 |
| ETH/USDT | 261 | 14.1 |

| block | trades | net (sized) |
|---|---|---|
| 2019-01-01 | 49 | 19.04% |
| 2019-07-01 | 42 | 0.81% |
| 2020-01-01 | 39 | 18.42% |
| 2020-07-01 | 53 | 26.79% |
| 2021-01-01 | 41 | 2.29% |
| 2021-07-01 | 43 | 1.25% |
| 2022-01-01 | 29 | -0.40% |
| 2022-07-01 | 40 | -0.00% |
| 2023-01-01 | 42 | 20.27% |
| 2023-07-01 | 43 | 1.63% |
| 2024-01-01 | 34 | 11.49% |
| 2024-07-01 | 42 | 0.15% |
| 2025-01-01 | 32 | -2.25% |

Exit reasons: {'stop': 282, 'signal': 184, 'time': 63}. Cost stress: 2x costs 8.4 bp; +10 bp slippage/side 11.7 bp; 30 bp stop slippage 14.9 bp. Bootstrap 95% CI of expectancy: [7.1, 29.2] bp.

## PORT_EQ_RISK_RELMOM

Members (priority order): C_breakout@4h, D_momentum@4h, C_breakout@1h. Trades offered by members: {'C_breakout@4h': 92, 'D_momentum@4h': 158, 'C_breakout@1h': 342}; taken after conflicts/limits: {'C_breakout@1h': 298, 'D_momentum@4h': 69, 'C_breakout@4h': 30}.

Daily P&L correlation between members (days with any P&L):

| | C_breakout@4h | D_momentum@4h | C_breakout@1h |
|---|---|---|---|
| C_breakout@4h | 1.00 | -0.01 | -0.02 |
| D_momentum@4h | -0.01 | 1.00 | 0.02 |
| C_breakout@1h | -0.02 | 0.02 | 1.00 |

Share of a member's trades overlapping a same-pair trade of another member: {'C_breakout@4h|D_momentum@4h': 0.532608695652174, 'C_breakout@4h|C_breakout@1h': 0.8804347826086957, 'D_momentum@4h|C_breakout@1h': 0.6455696202531646}

Combined: 397 trades, expectancy 13.0 bp/trade, PF 1.49, max DD 14.2%, net 64.0% over 6.4 years (annualised 8.0%), average capital per trade 19.8%, pair-time exposure 17.7%, cost drag 23.6% of equity.

Random-entry benchmark: count-weighted member-wise random entries (approximation; cross-member pair conflicts ignored).

Account-size simulation (production limits incl. cooldown and daily loss; exchange minimum 5 USDT; lot rounding; no drawdown halt so the full path is visible):

| start USDT | final equity | net | trades taken | skipped (reason: count) | max DD |
|---|---|---|---|---|---|
| 50 | 84.03 | 68.1% | 366 | {'below_min_notional': 23, 'cooldown': 8} | 12.8% |
| 100 | 168.27 | 68.3% | 387 | {'cooldown': 10} | 12.6% |
| 250 | 420.73 | 68.3% | 387 | {'cooldown': 10} | 12.6% |
| 500 | 841.60 | 68.3% | 387 | {'cooldown': 10} | 12.6% |
| 1000 | 1683.19 | 68.3% | 387 | {'cooldown': 10} | 12.6% |
| 5000 | 8416.19 | 68.3% | 387 | {'cooldown': 10} | 12.6% |

OOS breakdown:

| regime (at signal) | trades | mean trade return |
|---|---|---|
| bear | 54 | 0.67% |
| bull | 181 | 1.04% |
| sideways | 117 | 0.63% |
| stress | 45 | -1.21% |

| pair | trades | expectancy (bp) |
|---|---|---|
| BTC/USDT | 178 | 19.0 |
| ETH/USDT | 219 | 8.0 |

| block | trades | net (sized) |
|---|---|---|
| 2019-01-01 | 29 | 10.51% |
| 2019-07-01 | 32 | 1.62% |
| 2020-01-01 | 30 | 11.08% |
| 2020-07-01 | 32 | 24.42% |
| 2021-01-01 | 33 | 1.29% |
| 2021-07-01 | 33 | 1.90% |
| 2022-01-01 | 20 | -1.75% |
| 2022-07-01 | 23 | 3.50% |
| 2023-01-01 | 34 | 9.58% |
| 2023-07-01 | 38 | -5.71% |
| 2024-01-01 | 34 | -1.13% |
| 2024-07-01 | 33 | 0.35% |
| 2025-01-01 | 26 | -1.80% |

Exit reasons: {'stop': 176, 'signal': 141, 'time': 80}. Cost stress: 2x costs 5.7 bp; +10 bp slippage/side 8.2 bp; 30 bp stop slippage 10.6 bp. Bootstrap 95% CI of expectancy: [2.9, 23.8] bp.

## Interpretation

* Combining weakly correlated members raises trade counts, but it also stacks drawdowns, and it does not change the multiple-testing burden. Each portfolio is one more tested hypothesis in the Holm family.
* Small accounts (50–100 USDT) skip many trades because of the 5 USDT exchange minimum with wide 4h stops. The realised results then differ from the risk-sized research figures.
* No portfolio is approved or traded. Portfolios are not run as forward experiments in V3 (members are, individually).
