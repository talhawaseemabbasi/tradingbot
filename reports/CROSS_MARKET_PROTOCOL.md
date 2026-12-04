# Cross-market evaluation of the frozen BO_V3@4h rule: pre-registered protocol (cross-market-v6.0)

Owner-authorized (Proposal A, V6). Machine-readable version: `config/cross_market_v6.json`. **This protocol was
committed before any data for the new markets was downloaded or scored.** The commit hash and time are in git history.
Results: `reports/CROSS_MARKET_VALIDATION.md` and `reports/CROSS_MARKET_RESULTS.json`.

## Strategy (frozen; nothing may change)

The exact `EXP_BO4H_V3_v1` registry entry:
* frozen_hash `19d068d4…`, config_hash `04438780…`;
* `C3_breakout` 4h with n=20, Donchian-half exit, no higher-timeframe filter, no quality filter;
* **entry:** close > Donchian-20 high + 0.1×ATR14, volume z ≥ 1.5, ATR14 > ATR50;
* **stop:** 2×ATR14 clipped to the 4h bounds;
* **exit:** close < Donchian-10 low; stop and gap first; 100-bar time limit;
* no regime gate; 0.5% risk per trade.

SHA-256 prefixes of every code file involved are recorded in the JSON.

## Universe (fixed by rule, from data available before the window)

* **Snapshot:** CoinMarketCap's 2018-12-30 snapshot (the last weekly snapshot before 2019-01-01).
* **Top 15:** BTC, XRP, ETH, BCH, EOS, XLM, LTC, USDT, BSV, TRX, ADA, MIOTA, XMR, BNB, DASH.
* **Removed by rule:** BTC and ETH (used in development), USDT (stablecoin), BNB (exchange token).
* **Candidates (11):** XRP, BCH, EOS, XLM, LTC, BSV, TRX, ADA, MIOTA (IOTAUSDT), XMR, DASH.
* **Eligibility:** at least 36 months of continuous Binance 4h data inside 2019-01-01 → 2025-06-01, and median daily
  quote volume of at least 5M USDT. Delisted assets are **kept** for the period they traded, to limit survivorship
  bias. Eligibility is decided from data availability and volume only, never from strategy results.
* **Data:** data.binance.vision monthly klines, months 2018-01 → 2025-05 only. **Nothing from the holdout period is
  downloaded.**

## Execution

* **Primary: the V3 research simulator.** For this exact rule it matched Freqtrade on 143/143 entries.
  * Costs as in development: 0.10% fee + 0.02% half-spread + 0.03% slippage per side, plus 0.05% extra on stops.
  * Sensitivity at 2× and 3× costs, because altcoin spreads are wider.
* **Portfolio:** at most 2 open positions, at most 1% aggregate open risk, earliest entry wins.
* **Secondary: a Freqtrade backtest** of the frozen registry on eligible assets still listed on Binance (production
  risk engine, 1000 USDT virtual as in the V3 dual evaluation). Delisted assets can't be loaded by Freqtrade.
* OHLCV data cannot prove historical fill quality; all costs are assumptions.

## Statistics and decision

* **One test:** H0 is that the pooled mean net r per trade ≤ 0. It uses a one-sided calendar-month block bootstrap
  (trades from the same month are resampled together, keeping cross-asset dependence), 10,000 draws, seed 41,
  **alpha 0.01**. PSR and DSR (N=302) are reported for context about the prior research history.
* **SUPPORTIVE** requires all of:
  * p ≤ 0.01;
  * pooled PF ≥ 1.3;
  * pooled mean r > 0 at 2× costs;
  * at least 60% of assets with positive net r;
  * the top 5 trades carry less than 50% of net profit;
  * no single asset carries more than 40% of net profit;
  * the Freqtrade portfolio is net positive with PF ≥ 1.3.
* **NEGATIVE** if the pooled mean r ≤ 0 at base costs, or the pooled PF < 1.0.
* **INCONCLUSIVE** otherwise, including a positive but non-significant result.
* SUPPORTIVE is supporting evidence only. It shares the 2019–2025 market history and approves nothing.

**Termination:** this is the last historical experiment on BO_V3@4h. No parameter search, filter change, universe
expansion or re-run follows, whatever the result.
