# Execution parity report — research simulator vs Freqtrade production path

Configuration: Donchian breakout 1h (n = 55, volume z ≥ 1.5, 2 × ATR stop, exit < prior 27-bar low, 100-bar time limit), BTC/USDT + ETH/USDT, 2021-01-01 → 2025-06-01 (development data only), 0.15 % per side. Freqtrade runs execute on 15m candles with the real TradeMind risk engine (`TradeMindV2Strategy`); the research simulator executes on 1h bars.

| Metric | Freqtrade before fix | Freqtrade after fix (A: pure execution) | Freqtrade after fix (B: production risk rules) |
|---|---|---|---|
| Trades (Freqtrade / research) | 365 / 364 | 363 / 364 | 354 / 364 |
| Research entries matched exactly (pair + timestamp) | 345 (94.8%) | 361 (99.2%) | 344 (94.5%) |
| Entry price difference (median / max, bp) | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |
| Stop distance Freqtrade − research (median bp of price) | -29.54 | -0.00 | -0.00 |
| Same exit reason (matched) | 92.5% | 99.2% | 99.1% |
| Identical exit timestamp (matched) | 32.5% | 39.9% | 39.0% |
| Matched return diff vs cost-matched research (mean bp) | -37.46 | -0.13 | -0.13 |
| Matched same outcome sign / correlation | 95.9% / 0.763 | 100.0% / 1.000 | 100.0% / 1.000 |
| Mean net return per trade: Freqtrade | 0.394% | 0.565% | 0.527% |
| Mean net return per trade: research (as run / cost-matched) | 0.540% / 0.570% | 0.540% / 0.570% | 0.540% / 0.570% |
| Freqtrade ÷ research mean (as run / cost-matched) | 72.9% / 69.1% | 104.5% / 99.1% | 97.5% / 92.5% |
| Research-only trades (mean return) | 19 (0.787%) | 3 (-0.927%) | 20 (0.745%) |
| Freqtrade-only trades (mean return) | 20 (4.049%) | 2 (-2.316%) | 10 (-0.503%) |

## Findings

1. **Implementation defect (fixed in `be20688`)** — `custom_stoploss` used Freqtrade's `stoploss_from_open()` with the fee-inclusive `current_profit`. That helper treats the profit as a pure price ratio, so every stop was placed ≈ 2 × 0.15 % ≈ 30 bp tighter than the stop the risk engine sized for (median stop distance 1.72 % → ~17 % tighter). Effect: more and earlier stop-outs and lower returns (the "~27 % lower" V2 observation). Now the stop is set as an absolute price `open × (1 − stop)` via `stoploss_from_absolute()`; regression tests pin it.
2. **Entries are identical** — same timestamp (signal on the 1h close → next 15m open = next 1h open) and identical price.
3. **Cost-model difference by design** — the research simulator charges an extra 0.05 % adverse slippage on stop exits; Freqtrade's `--fee 0.0015` does not. The "cost-matched" research column removes that term to compare like with like; the research simulator is the more conservative of the two on stops.
4. **Granularity difference by design** — Freqtrade evaluates stops/exits on 15m candles, the simulator on 1h bars with a stop-first rule. Residual exit-reason/timestamp differences after the fix come from this and from Freqtrade's optimistic same-candle handling of raised stops.
5. **Risk-rule difference by design** — run B applies the live risk engine (3-loss 24 h cooldown, 2 % daily loss pause, 1 % aggregate risk), which skips some research trades; run A removes those rules to isolate the execution engine.

Exit-reason cross-tab (research → Freqtrade, matched trades) and the worst individual mismatches are in `reports/research_v3/parity.json`.

**Parity verdict (pure execution, after fix): WITHIN the pre-registered parity tolerance** (Freqtrade mean ≥ 70 % of cost-matched research mean: 99.1%; entries matched ≥ 80 %: 99.2%).

