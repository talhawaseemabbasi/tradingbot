# Strategies

All strategy families are deterministic functions of **closed** candles (`backend/trademind/research/strategies_v2.py`),
shared by the research engine and the production decision engine. Grids are pre-registered in
`config/research_v2.json`; no other parameter values were tried. Measured results:
[reports/STRATEGY_COMPARISON.md](../reports/STRATEGY_COMPARISON.md).

Common rules: long-only spot, one position per pair, entry at the next candle's open, stop = k × ATR(14) clipped to the
timeframe's bounds (15m 0.4–3%, 1h 0.6–5%, 4h 1–8%, 1d 2–12%), all-in cost 0.15%/side plus 0.05% extra on stops.

| Family | Entry (on bar close) | Exit | Grid |
|---|---|---|---|
| **A Trend following** | EMA fast crosses above EMA slow, close > EMA200, ADX > min, volume z > 0, higher-timeframe close > EMA50 | EMA fast < slow, stop, 100 bars | EMA (20,50)/(10,30); ADX 20/25; stop 2/3 ATR |
| **B Mean reversion** | RSI(14) < low and close < lower Bollinger; regime filter: ADX < 25 (range) **or** close > EMA200 (uptrend dips) | close > Bollinger mid, take-profit 2R, stop, 24 bars | RSI 25/30; BB 2.0/2.5σ; stop 1.5/2.5; filter ×2 |
| **C Breakout** | close > prior-N-bar high + 0.1 ATR (false-break filter), volume z > min, ATR(14) > ATR(50) (volatility expansion) | close < prior N/2-bar low, stop, 100 bars | N 20/55; volume z 0.5/1.5; stop 2/3 |
| **D Momentum** | ROC(n) z-score crosses above min, ≥ 50% up bars in last 24 (persistence), higher-timeframe uptrend | ROC(n) < 0 (deterioration), stop, n bars | n 12/48; z 1/2; stop 2/3 |
| **E Trend pullback** | uptrend (EMA50 > EMA200, rising, ADX > 20), previous bar dipped to EMA20 with RSI < max, recovery bar (close > open and > previous high) | take-profit R, stop, 48 bars | RSI 40/50; TP 1.5/2.5R; stop 1.5/2.5 |
| **G Higher timeframe** | families A–E on 4h and 1d | — | — |
| **F AI-assisted** | see docs/AI_MODELS.md (direct prediction F1, meta-labelling F2) | | |

Variants per family × timeframe:
* **walk-forward**: each 6-month block uses the config with the best *training* t-statistic (≥ 30 training trades,
  positive mean). Otherwise it abstains (holds cash).
* **regime-gated**: trades only in regimes (bull/bear/sideways/stress) where that config was profitable in training (≥ 20 trades).
* **adaptive portfolio** (per timeframe): union of regime-gated families, one position per pair.

Benchmarks: cash, buy-and-hold (50/50), the V1 EMA rule, and a random-entry benchmark per candidate (same exits, same
trade counts per block, 200 draws). **No strategy passed the pre-registered gates** (see the comparison report).
Production status: `config/approved_strategies.json` has **no paper strategies**. The three strongest candidates run
in **shadow** mode (logged, never traded).

## Market regimes (`backend/trademind/research/regimes_v2.py`)
Causal labels on closed 4h candles (cross-checked with the daily trend): bull/bear/sideways, strong/weak trend (ADX),
high/normal/low volatility (rank vs trailing 90 days), stress (> 20% below the 30-day high, or extreme volatility
with a > 10% fall), uncertain (4h vs daily trend conflict). Used for regime gating and per-regime reporting.
HOLD is the default action.
