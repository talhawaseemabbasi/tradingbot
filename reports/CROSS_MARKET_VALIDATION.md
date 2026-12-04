# Cross-market validation of the frozen BO_V3@4h rule: results

**Outcome: INCONCLUSIVE** (mechanical application of the pre-registered rules). The frozen rule makes money on
average on previously unexamined altcoins, but the evidence is **not statistically significant at the registered
level**, it is **dominated by a few trades**, and the realistic portfolio **breaches the 10% drawdown limit**. It does
not demonstrate a commercially usable edge.

* **Protocol:** `config/cross_market_v6.json` / `CROSS_MARKET_PROTOCOL.md`, committed in **a54bf77 (2026-12-04
  21:17 UTC), before any new-market data existed** on this machine. Eligibility was fixed from data availability and
  volume only in **a5baff8**, before any strategy result. There was one research run and one Freqtrade run. Machine-readable:
  `CROSS_MARKET_RESULTS.json`; trades: `reports/research_v6/trades.csv`.
* **Strategy:** the exact `EXP_BO4H_V3_v1` entry (frozen_hash `19d068d4…`, config_hash `04438780…`).
  * **Harness check:** the same code on the original BTC/ETH data reproduces the stored V3 statistics exactly (157 trades,
    expectancy 0.004670), so the pipeline is unchanged.
* **Window:** entries 2019-01-01 → 2025-06-01 (development period). The research path downloaded nothing at or after
  2025-06-01. Freqtrade's downloader for the secondary path overshot the requested end date; those candles were
  **never loaded or scored** (backtest evaluated only to 2025-06-01) and were deleted afterwards (PROTOCOL_CHANGES #12).
  No strategy result exists for the holdout window.
* **Universe:** the top 15 by market capitalisation on CoinMarketCap 2018-12-30, minus BTC, ETH, USDT and BNB, gives
  11 candidates. **Eligible (8):** XRP, BCH, EOS, XLM, LTC, TRX, ADA, XMR (delisted 2024-02, kept for the period it
  traded). **Excluded by rule:**
  * BSV: delisted from Binance after 3.6 months;
  * IOTA: median daily volume 3.3M USDT;
  * DASH: median daily volume 4.2M USDT.

## 1. Research path (primary; standalone per asset, 0.5% risk sizing, development cost model)

| asset | trades | win rate | PF | mean r / trade | net r | max DD (standalone) | buy & hold (same window) |
|---|---|---|---|---|---|---|---|
| XRP | 82 | 31.7% | 2.84 | +0.58% | +47.8% | 4.7% | +502% (DD 83%) |
| XLM | 85 | 31.8% | 3.18 | +0.65% | +54.8% | 7.2% | +133% (DD 90%) |
| ADA | 83 | 37.3% | 2.29 | +0.32% | +26.2% | 3.5% | +1534% (DD 92%) |
| BCH | 81 | 28.4% | 1.74 | +0.21% | +17.4% | 6.3% | +91% (DD 94%) |
| EOS | 85 | 28.2% | 1.35 | +0.11% | +9.5% | 8.7% | −70% (DD 97%) |
| TRX | 83 | 27.7% | 1.33 | +0.11% | +9.0% | 7.0% | +1278% (DD 78%) |
| LTC | 91 | 30.8% | **0.87** | **−0.04%** | **−3.5%** | 11.4% | +176% (DD 89%) |
| XMR | 59 | 28.8% | **0.69** | **−0.10%** | **−6.0%** | 9.4% | +128% (DD 78%) |
| **pooled** | **649** | 30.7% | **1.80** | **+0.24%** | +155% (sum) | 23.5% (sequential, unconstrained) | equal-weight B&H mean +471% |

Average win +1.76% vs average loss −0.43% of equity per trade.

**Statistics**
* **Pre-registered test** (calendar-month block bootstrap, 10,000 draws): mean r +0.239%, 95% CI **+0.02% … +0.54%**,
  one-sided **p = 0.050**. That fails the registered alpha of 0.01.
* **Per-trade Sharpe: 0.104**, versus 0.27–0.29 on BTC/ETH. Out of sample the edge is about **2.5–3× weaker**,
  consistent with the selection-bias shrinkage predicted in `STATISTICAL_POWER_REVIEW.md`.
* **PSR(>0) 0.99999; DSR vs the registered SR0 0.528 (N=302) = 0.0.** It is far below what the best of the prior
  research trials would show by luck.
* **Effective sample:** 649 trades fall into **182 independent time clusters** (design effect 3.6). Coins break out
  together, so the 8 markets carry much less than 8× the evidence.
* **Random entries** with the same exits, counts and asset/half-year mix average +0.08% per trade; the strategy beats
  them (p = 0.005). Most of the result comes from trend exposure, not from the entry timing alone.

**Costs** (pooled): 1× costs +0.24% / PF 1.80; **2×** +0.19% / PF 1.62; **3×** +0.14% / PF 1.47. The result is
cost-robust at these levels; real altcoin spreads in fast markets are unknown (OHLCV only).

**Concentration:** the top 5 trades give **66%** of net profit and the top 10 give 86%. XLM and XRP alone give 66% of
net. 6 of 8 assets are positive.

**By year:**

| 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 (5 months) |
|---|---|---|---|---|---|---|
| +0.18% (PF 1.68) | +0.23% (1.75) | +0.14% (1.42) | **−0.18% (0.42)** | +0.25% (1.80) | **+0.86% (4.00)** | −0.04% (0.84) |

**By regime:** bull +0.17% (384 trades), sideways +0.36% (184), bear +0.66% (43), **stress −0.20% (36)**.

## 2. Portfolio (pre-registered combine rule: ≤ 2 positions, ≤ 1% open risk)

* 347 trades; **+166% compounded over 6.4 years (16.5% a year)**; PF 2.14; daily Sharpe 1.04.
* **Max drawdown 13.8%**, above the 10% production limit.
* This is a historical simulation. OHLCV does not prove fill quality.

## 3. Freqtrade production path (secondary; 6 eligible assets still listed: XRP, BCH, XLM, LTC, TRX, ADA)

The frozen registry, the production risk engine with the experiment risk config, 1000 USDT virtual and 0.15% per
side gave **172 trades from 2019-01 to 2022-09, +46.9%, PF 1.72**.
* Then the **10% maximum-drawdown halt fired (2022-09)**. It requires human review, so the live system would have
  stopped trading for the remaining 2.7 years of the window. Exit reasons: 86 signal, 83 stop, 3 time limit.
* Matched entries against the research path on the same assets: 57%. That is expected, because Freqtrade enforces the
  2-position limit, cooldowns and the halt, while the research trades are standalone.

## 4. Classification (pre-registered criteria, applied in code)

| criterion | result |
|---|---|
| bootstrap p ≤ 0.01 | **FAIL** (0.050) |
| pooled PF ≥ 1.3 | pass (1.80) |
| pooled mean r > 0 at 2× costs | pass (+0.19%) |
| ≥ 60% of assets positive | pass (6/8) |
| top 5 trades < 50% of net | **FAIL** (66%) |
| no asset > 40% of net | pass (35%) |
| Freqtrade portfolio net > 0 and PF ≥ 1.3 | pass (+46.9%, PF 1.72), **but halted by the 10% drawdown limit in 2022** |

NEGATIVE was not triggered (mean r > 0, PF ≥ 1). **Verdict: INCONCLUSIVE.**

## 5. Interpretation

* **Is the BO_V3@4h hypothesis supported?** Only weakly. The rule *generalises in sign* (positive on 6 of 8 new
  markets, robust to 3× costs, better than random entries). But its strength is about a third of the BTC/ETH estimate,
  it is not significant at the registered level, it depends on a handful of large trend moves (especially 2024), it
  lost in 2022 and in stress regimes, and a realistic portfolio hits the 10% drawdown limit.
* **Is a commercially useful edge demonstrated?** **No.** At a per-trade Sharpe of about 0.1, confirming it
  prospectively would take on the order of 1,000+ trades (decades at this frequency), and its drawdown profile
  conflicts with the existing risk limits.
* **Is further research scientifically justified?** **Not as active research.** The pre-registered termination rule
  applies: no parameter search, filter change, universe expansion or re-run. Searching for a variant that "fixes" 2022
  or the drawdown would be exactly the optimisation this project has ruled out. The forward paper accounts may keep
  running at negligible cost as passive monitoring.
* **Caveats:** same calendar period and common crypto factor (not temporal confirmation); OHLCV-based fills; a
  CoinMarketCap ranking snapshot taken from one public page (ranks 21+ were not needed).
