# Research protocol (preregistered)

Written and committed **before** model results were viewed. The thresholds and splits live in
`config/research.json`. Changing them after seeing results invalidates the study; any change must be
recorded with a reason in `reports/PROTOCOL_CHANGES.md`.

## Hypothesis

A LightGBM regressor on causal 15m/1h/4h features predicts the log return from the **next candle's
open** (the earliest executable price after a signal on a closed candle) to the close four candles
later. Entering only when the prediction exceeds the modelled round-trip cost (0.30%) plus a 0.10%
margin produces positive net expectancy. This is a hypothesis. It is not a claim of profitability.

## Data

* Public Binance spot OHLCV for BTC/USDT and ETH/USDT (15m, 1h, 4h), downloaded through Freqtrade/CCXT.
  Binance is used as a **research data source only**. This is not a statement that it is licensed or
  available to the operator.
* Data starts 2021-08-01, which gives pre-roll for 90-day training windows and 200-period 4h indicators.
* Quality checks and file hashes are in `reports/data_manifest.json`. Gaps from exchange outages are
  reported and **not filled**.

## Splits

| Segment | Dates | Use |
|---|---|---|
| Pre-roll | 2021-08-01 to 2021-12-31 | indicator warm-up and the first training windows only |
| Development (walk-forward OOS) | 2022-01-01 to 2025-06-01 | every prediction comes from a model trained only on the previous 90 days. Weekly retrain in backtests (`backtest_period_days=7`). Each candidate is fit on the first ~83 days and evaluated on the last 7 days of its window (purged), then promoted or rejected |
| Locked holdout | 2025-06-01 to data end (2026-12) | evaluated once, after the design is frozen. Every access is logged in `reports/holdout_access.jsonl`, and a second configuration marks it contaminated |

Within each training window, rows whose label resolves after the evaluation-window start are purged.
FreqAI computes backtest targets only on data before each training cutoff (verified in source).
Scalers are fit on fitting rows only.

## Execution assumptions (backtests)

* Signals use closed candles only. Entry is at the **next candle's open**, with no same-candle fill.
* Costs are 0.15% per side (0.10% taker fee + 0.02% half-spread + 0.03% slippage), applied on entry and exit.
  The stress test doubles this to 0.30% per side.
* Missed-fill stress: 10% of approved entries are dropped (deterministic hash).
* Within a candle, exits are checked in this order: exit signals / take-profit / time limit at the candle
  **open**, then the stop at the candle low. A candle that opens below the stop exits at the open
  (`stop_gap_exit`). Freqtrade only applies its own "worst case" fill to trailing stops in the entry candle.
  Our open-price gap exit covers the gap-down case that Freqtrade would otherwise fill at the stop price.
* Exchange minimum notional and lot step are enforced by the risk engine, which skips rather than rounds up.
* Latency: one-candle signal-to-execution delay (15 minutes) is inherent. Intra-candle latency is not modelled.

## Comparisons (identical dates and starting capital)

These all use the same risk gate, sizing, stop, take-profit and time limit as the model:
* **Cash**: zero return.
* **Buy-and-hold**: equal split, held to the end, same fees. It bypasses the risk gate and is a benchmark only.
* **Random entries**: seeded, using the same filters and exits.
* **EMA trend baseline**: EMA20/50 cross with the EMA200 and 1h trend filter.
* **LightGBM model**: the primary candidate.
* **Random Forest model**: a comparison only, not a candidate.

## Lookahead and recursive analysis

Freqtrade's `lookahead-analysis` and `recursive-analysis` force unlimited open trades and a fixed $10k stake.
TradeMind's fail-closed risk gate refuses that setup, so no trades would occur and the tools couldn't run.
They therefore run on **analysis-only wrappers** (`user_data/strategies_analysis/AnalysisWrappers.py`).
The wrappers inherit the exact production feature, target and signal code, bypass only the stake/confirm gate,
and refuse to start in dry-run or live. The analysis overrides only make signals frequent enough to test
(trend filter off; for the model, near-zero entry threshold and relaxed promotion).

Freqtrade notes that FreqAI target/prediction columns (`&-…`) can be flagged spuriously by lookahead-analysis.
We therefore also run a **direct truncation test**: the real model configuration is backtested twice in
separate processes with different end dates, and every prediction on the shared candles (excluding the
shorter run's final boundary candle) must be identical. A model flag is accepted as the documented
caveat only if it is limited to `&-…` columns and their derived signals **and** the truncation test passes.

## Metrics

Trade count, win rate, average net win and loss, expectancy per trade, profit factor, net return,
maximum drawdown on the mark-to-market equity curve (hourly), Sharpe and Sortino from **daily** returns
annualised with √365, exposure, annualised turnover, fees, regime breakdown (BTC 30-day trend and
volatility at entry), calendar-year breakdown, and 95% circular block-bootstrap intervals.

## Gates (all must PASS; otherwise the system stays paper-only)

| Gate | Threshold |
|---|---|
| Sample size | ≥ 100 closed OOS trades |
| Net expectancy | > 0 after costs |
| Profit factor | ≥ 1.5 |
| Max drawdown | ≤ 10% (mark-to-market) |
| Cost stress | expectancy > 0 at 2× costs |
| Regime stability | ≥ 3 regimes with ≥ 10 trades and none below −0.2% per trade |
| Expectancy CI | lower 95% bound > 0 |
| Lookahead | no bias flagged by `freqtrade lookahead-analysis` |
| Tests | 0 failing tests |
| Holdout | evaluated with a single configuration |

A **FAIL** or **INCONCLUSIVE** result means: do not tune to pass, do not go live, and keep paper-trading
only if useful for operational testing. A **PASS** still requires 60–90 days of continuous paper trading
and the independent review in `docs/LIVE_CHECKLIST.md`. It is not evidence of future profit.

---

# V2 protocol (pre-registered 2026-12-04 10:30 UTC, commit `d138e5d`)

The machine-readable source of truth is `config/research_v2.json`. It was committed before any V2 experiment ran.

* **Universe**: BTC/USDT and ETH/USDT only. Expansion criteria (point-in-time liquidity and listing age, delisted pairs
  included) are documented but were not used, to avoid survivorship bias and an unbounded search.
* **Data**: 2017-08-17 → latest closed candle; 5m (signal study only), 15m, 1h, 4h, 1d. Development data is truncated
  at 2025-06-01 *before* indicators are computed. Development-slice hashes: `reports/research_v2/dev_data_hashes.json`.
* **Periods**: training from 2018-01-01 (expanding for rules, 730-day rolling for ML); 13 six-month OOS blocks
  2019-01 → 2025-06 with a 7-day embargo; **holdout 2025-06-01 → latest, locked**.
* **Execution model**: next-open entries, stop-first intrabar rule, gap fills at the open, 0.15%/side all-in costs + 0.05%
  stop slippage, one position per pair, timeframe-specific stop bounds.
* **Budget**: families A–E × {15m, 1h, 4h, 1d} with fixed grids (192 configurations), a regime-gated variant per family×timeframe,
  an adaptive portfolio per timeframe, F1 direct AI (12), F2 meta-labelling (12), signal study (32 diagnostic cells).
  No other configurations. 263 trials were counted for the deflated Sharpe ratio.
* **Statistics**: circular block bootstrap (block 10, 2000 draws), Holm across all 71 candidates, deflated Sharpe, and a
  random-entry benchmark (same exits and trade counts, 200 draws).
* **Gates** (all required): ≥ 200 OOS trades; Holm-adjusted p < 0.05 with positive expectancy; profit factor ≥ 1.5;
  max DD ≤ 10%; positive at 2× costs; beats random entries (p < 0.05); ≥ 60% of blocks positive; no regime below
  −0.3%/trade; both pairs positive; deflated-Sharpe probability ≥ 0.95; ML candidates must beat the same candidates
  without ML. Too few trades → INCONCLUSIVE, unless the confidence interval is wholly below zero (FAIL).
* **Holdout policy**: opened at most once, only for frozen candidates that pass every development gate.
* **Outcome (2026-12-04)**: 0 of 71 passed (40 FAIL, 31 INCONCLUSIVE). The holdout stays sealed. Deviations are listed in
  `reports/PROTOCOL_CHANGES.md` (#5–#7); none changed the outcome.
