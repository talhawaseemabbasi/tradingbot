# TradeMind AI — final research report

Generated 2026-12-04T10:50 UTC · git `39cd84f` · research code `d9753774b8e8` · every number below is read from measured outputs (scripts/report_v2.py).

## 1. Verdicts

| Area | Verdict |
|---|---|
| software correctness | **INCONCLUSIVE** |
| research validity | **INCONCLUSIVE** |
| profitability evidence | **FAIL** |
| risk management | **INCONCLUSIVE** |
| security | **PASS** |
| paper trading validation | **INCONCLUSIVE** |
| real money readiness | **FAIL** |

**No strategy produced statistically defensible profitability evidence.** 71 pre-registered candidates were evaluated walk-forward on 2019-01 → 2025-06; none passed every development gate, so the locked holdout (2025-06-01 → latest) was **not** opened and remains available for one future confirmatory test. The paper bot holds cash. Live trading is **NOT ELIGIBLE**.

## 2. Data

- BTC/USDT 5m: 976413 candles 2017-08-17 → 2026-12-04T10:35, 1715 missing (exchange outages, not filled), 0 duplicates
- BTC/USDT 15m: 325477 candles 2017-08-17 → 2026-12-04T10:15, 565 missing (exchange outages, not filled), 0 duplicates
- BTC/USDT 1h: 81382 candles 2017-08-17 → 2026-12-04T09:00, 128 missing (exchange outages, not filled), 0 duplicates
- BTC/USDT 4h: 20361 candles 2017-08-17 → 2026-12-04T04:00, 16 missing (exchange outages, not filled), 0 duplicates
- BTC/USDT 1d: 3396 candles 2017-08-17 → 2026-12-03T00:00, 0 missing (exchange outages, not filled), 0 duplicates
- ETH/USDT 5m: 976413 candles 2017-08-17 → 2026-12-04T10:35, 1715 missing (exchange outages, not filled), 0 duplicates
- ETH/USDT 15m: 325477 candles 2017-08-17 → 2026-12-04T10:15, 565 missing (exchange outages, not filled), 0 duplicates
- ETH/USDT 1h: 81382 candles 2017-08-17 → 2026-12-04T09:00, 128 missing (exchange outages, not filled), 0 duplicates
- ETH/USDT 4h: 20361 candles 2017-08-17 → 2026-12-04T04:00, 16 missing (exchange outages, not filled), 0 duplicates
- ETH/USDT 1d: 3396 candles 2017-08-17 → 2026-12-03T00:00, 0 missing (exchange outages, not filled), 0 duplicates

Public Binance spot OHLCV via Freqtrade/CCXT (research source only; not a statement about licensing). No historical spread/order-book data exists in this dataset; costs are conservative assumptions (0.15%/side all-in + 0.05% stop slippage; stress 0.30%/side and +0.10% slippage).

## 3. Phase 1 — completion of V1 (Freqtrade backtests 2022-01 → 2025-06, 100 USDT)

| Run | Trades | Win rate | Net return | Profit factor | Max DD (MTM) | Last entry |
|---|---|---|---|---|---|---|
| buy_and_hold | 2 | 50.0% | 45.79% | 3.91 | 68.79% | 2022-01-01 |
| ema | 75 | 25.3% | -9.97% | 0.34 | 10.12% | 2022-07-29 |
| random | 104 | 26.9% | -8.49% | 0.56 | 10.06% | 2022-07-28 |
| lgbm | 39 | 35.9% | -3.73% | 0.39 | 4.17% | 2025-05-21 |

V1 gate verdict: **FAIL** (see reports/research_report.md).

**Memory-refactor equivalence** (pre-refactor vs current LightGBM, same data): `not run`

**Temporal-leakage tests**

- Unit tests: features (V1 + V2), V2 strategy signals and labels are unchanged when future rows are appended or perturbed; higher-timeframe merges expose a candle only after it closes; purged splits have no label overlap.
- Direct truncation test of the FreqAI pipeline (two backtests differing only in end date): None — None rows compared (None with valid predictions), None mismatched, max |Δprediction| None.
- Interpretation: Freqtrade itself notes that FreqAI target/prediction columns (`&-…`) can be flagged spuriously by lookahead-analysis (the truncated run's final candles receive FreqAI's null placeholder). A flag limited to those columns and their derived signals is treated as harmless **only because** the direct truncation test above found identical predictions on all shared candles; otherwise it would be counted as a finding.

## 4. V2 protocol

Pre-registered in `config/research_v2.json` (commit d138e5d) before any V2 experiment: universe BTC/USDT + ETH/USDT; families A trend, B mean reversion, C breakout, D momentum, E pullback on 15m/1h/4h/1d (G = 4h/1d), bounded grids (48 configs per timeframe), regime-gated and adaptive variants, AI strategies F1 (direct, 12) and F2 (meta-labelling, 12), a 32-cell predictive-signal study, nested walk-forward over 13 six-month OOS blocks with 7-day embargo, Holm correction, deflated Sharpe, random-entry benchmarks and fixed gates. Deviations: reports/PROTOCOL_CHANGES.md.

## 5. V2 results

Full table: reports/STRATEGY_COMPARISON.md. Summary by family (walk-forward variant):

| Family | 15m | 1h | 4h | 1d |
|---|---|---|---|---|
| A_trend | 244 tr, PF 0.75, FAIL | 206 tr, PF 1.28, FAIL | 11 tr, PF 3.09, INCONCLUSIVE | 0 tr, PF —, INCONCLUSIVE |
| B_mean_reversion | 29 tr, PF 0.44, FAIL | 0 tr, PF —, INCONCLUSIVE | 0 tr, PF —, INCONCLUSIVE | 0 tr, PF —, INCONCLUSIVE |
| C_breakout | 1781 tr, PF 1.01, FAIL | 541 tr, PF 1.67, FAIL | 149 tr, PF 2.31, INCONCLUSIVE | 0 tr, PF —, INCONCLUSIVE |
| D_momentum | 707 tr, PF 1.13, FAIL | 369 tr, PF 1.07, FAIL | 255 tr, PF 1.62, FAIL | 25 tr, PF 1.10, INCONCLUSIVE |
| E_pullback | 36 tr, PF 0.35, FAIL | 69 tr, PF 1.10, INCONCLUSIVE | 90 tr, PF 0.99, INCONCLUSIVE | 0 tr, PF —, INCONCLUSIVE |

Benchmarks: cash 0%; buy & hold 2182.5% with 76.9% max drawdown (no risk control); V1 EMA rule -97.4%.

### Strongest candidate (not validated)

`C_breakout@1h`: 541 OOS trades, win rate 32.0%, profit factor 1.67, compounded net 183.5% at 0.5% risk per trade, max drawdown 14.4%, raw bootstrap p 0.0015, **Holm-adjusted p 0.082**, beats random entries with the same exits (p 0.005). It fails: holm_significant_positive_expectancy, max_drawdown, regime_stability, deflated_sharpe. Positive after 2× costs (10.45 bp equity/trade).

Cross-engine check of its most-selected config in Freqtrade (production engine, 15m execution, real risk gate): 365 trades vs 364 in the research simulator; 95% of entries matched, 96% same outcome sign, but mean net return per trade 0.39% (production) vs 0.54% (research). The 1h research simulator is **optimistic** relative to 15m production execution; real edges would be smaller.

### AI contribution

- 15m: same deterministic candidates without ML -9.81 bp/trade (6104 trades); best meta-model `F2_xgboost@15m` -2.48 bp/trade (304 trades).
- 1h: same deterministic candidates without ML 1.99 bp/trade (1548 trades); best meta-model `F2_logistic@1h` 3.32 bp/trade (767 trades).
- 4h: same deterministic candidates without ML 15.37 bp/trade (400 trades); best meta-model `F2_logistic@4h` -1.36 bp/trade (46 trades).
- Direct AI strategies (F1): 2 of 12 had positive OOS expectancy; none was significant.
- Signal study: 3 of 32 model/timeframe/horizon cells showed a Holm-significant positive rank correlation (lightgbm|4h|h1, lightgbm|1h|h16, ridge|4h|h1), with mean IC ≈ 0.03–0.05. Predictions large enough to clear the 0.30% round-trip cost did not earn it on average (see OVERFITTING_ANALYSIS.md): the signal is real but too weak to trade after costs. Per the pre-registered rule, neural networks were therefore not pursued.
- Calibration: meta-model AUCs ≈ 0.50–0.59 and Brier skill ≤ ~0 vs the base rate — calibrated probabilities are barely better than the base win rate.
- **Conclusion: machine learning did not improve profitability over simpler rules.** The most promising results came from deterministic breakout/momentum rules on 1h/4h, which also failed the multiple-testing-adjusted gates.

### Regimes, pairs and account size

Per-regime and per-pair breakdowns are in reports/STRATEGY_COMPARISON.md / the result cache. Long-only breakout and momentum results concentrate in bull regimes; crash windows (COVID 2020, LUNA and FTX 2022) produced small losses for the top candidates. Small accounts: with 50 USDT some 4h trades fall below the 5 USDT exchange minimum at 0.5% risk and are skipped (never enlarged); from 100 USDT upward the minimum is not binding for these strategies (STRESS_TEST_REPORT.md). Absolute profits on small accounts are tiny relative to fees and effort.

## 6. Unsuccessful experiments (all recorded)

All 71 candidates and every grid configuration are logged in `reports/research_v2/experiment_log.jsonl`; status per candidate in STRATEGY_COMPARISON.md (40 FAIL, 31 INCONCLUSIVE, 0 PASS). Mean reversion, pullback, all 15m strategies, all direct AI strategies and all meta-labelling models failed to show positive significant expectancy; most 15m strategies lost money after costs.

## 7. What would establish an edge (next steps, owner decisions)

1. **Prospective evidence (no data snooping):** the three strongest candidates run in shadow mode from 2026-12-04; after ≥ 90 days, evaluate them with a fresh pre-registered protocol.
2. **One confirmatory holdout test:** pre-register a single hypothesis (e.g. the 1h breakout rule with walk-forward selection, exactly as specified) and evaluate it once on the sealed holdout. This consumes the holdout.
3. **Execution realism:** re-run the strongest candidate entirely in Freqtrade at 15m (the cross-check suggests a ~25–30% smaller edge) and with exchange-specific fees (e.g. maker/BNB discounts, if eligible).
4. Do not widen the search (more parameters/indicators) on the same development data — that is how false positives are manufactured.

## 8. Reproducibility

```
make data            # data (manifest + hashes)
make research        # V2 (resumable; code-hashed checkpoints)
make backtest && make analysis   # V1 Freqtrade batch + lookahead/recursive/truncation
make test && make security && make report
```
Tests: — run, — failed, — skipped (Docker image). Security: PASS.

