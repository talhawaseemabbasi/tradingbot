# Independent evidence proposal for the frozen BO_V3@4h rule (PROPOSAL, not executed)

**Status: proposal only. Nothing in it has been run.** No new data has been downloaded, and the rule has not been
applied to any new market. It needs (1) your written approval, (2) ideally an independent reviewer's sign-off on this
text, and (3) a commit of the frozen protocol **before** any data is touched. If approved, it runs once. It cannot
change any existing status, gate or requirement.

## 1. Which evidence sources are genuinely independent?

| source | independent of the BO_V3@4h development? | verdict |
|---|---|---|
| **Future BTC/ETH observations** (EXP_BO4H_V3_v1, since 2026-12-04 20:12 UTC) | yes, fully (prospective) | the gold standard, but slow (`STATISTICAL_POWER_REVIEW.md`: 6+ years) |
| BTC/ETH on other exchanges (Coinbase, Kraken, …), same period | **no**: the same price path within basis points, so the same trades | useful only for execution robustness, **not** as evidence |
| BTC/ETH before 2019 (2017-08 → 2018-12) | **no**: 2018 was in the training windows used to select the configuration; 2017 is a few months of warm-up | not usable |
| BTC/ETH 2025-06 → 2026-12 (the locked holdout) | **no**: information-exposed (`HOLDOUT_INTEGRITY.md`), and you did not authorize opening it | **excluded** |
| **Other liquid spot markets, 2019-01 → 2025-06** (never examined by any TradeMind strategy) | **partly**: different instruments, never seen during development; but the same calendar period, a strong common crypto factor (altcoin-BTC correlations are typically high), and a rule designed with knowledge of that period's market history | the only source available quickly; it gives **supporting, not confirmatory**, evidence, and its main value is falsification |
| Other liquid spot markets, 2025-06 → 2026-12 | partly, but inside the time window of the exposed holdout | **excluded** from the confirmatory test (it may be reported descriptively, only if you separately approve) |
| Published research | not evidence about this configuration | prior plausibility only (section 6) |

## 2. Hypothesis and frozen rule

* **H0:** the frozen rule's mean net per-trade return r is ≤ 0 on the pre-registered universe. **H1:** > 0.
* **Rule:** exactly `config/experiments/EXP_BO4H_V3_v1/registry.json` (C3_breakout n=20, Donchian-half exit, no HTF
  filter, no quality filter, 2×ATR stop clipped to the 4h bounds, ATR14 > ATR50, 0.1 ATR buffer, volume z ≥ 1.5,
  100-bar limit). Same research simulator, same cost model (0.15% per side plus the existing slippage model), same
  0.5% risk sizing and one position per pair. **No parameter, filter or exit may change.**
* **Window:** 2019-01-01 → 2025-06-01 entries, exits truncated at 2025-06-01, the same as development. The holdout
  window is excluded.

## 3. Universe: fixed by rule, before any performance is seen (no cherry-picking)

1. Start from the **top 15 assets by market capitalisation on 2019-01-01** (a dated public snapshot, recorded with its
   URL and hash in the frozen protocol). Fixing the date at the *start* of the window avoids survivorship and hindsight
   selection.
2. Remove BTC, ETH, stablecoins, wrapped or pegged assets, and exchange tokens.
3. Keep assets with a Binance spot `<ASSET>/USDT` pair that has continuous 4h data for at least 3 years of the window,
   and median daily quote volume of at least 5 million USDT over the window. Assets that were later delisted are **kept**
   for the period they traded.
4. The resulting list is written into the protocol and committed **before** the strategy is run. Assets are never added
   or removed afterwards, whatever their results.

Expected size: about 7–10 assets. The universe expansion is for **evidence only**: it does not add these markets to
any trading account.

## 4. Pre-registered analysis

1. **Phase 1, independence measurement** (no strategy performance computed): correlation of each asset's 4h returns
   with BTC and ETH, and the share of calendar time in which several assets are simultaneously trending. These go into
   the report as-is.
2. **Phase 2, a single run** of the frozen rule on all assets. The primary statistic is the pooled mean net r per
   trade. Inference uses a **calendar-time block bootstrap** (monthly blocks resampled jointly across assets, 10,000
   draws, seed 41), which respects the cross-sectional dependence. One-sided, **alpha 0.01**, one test, no
   alternatives, no re-runs.
3. **Pass criteria (all must hold):**
   * p ≤ 0.01;
   * pooled PF ≥ 1.3;
   * positive net r after doubling costs;
   * at least 60% of assets with positive net r;
   * the top 5 trades carry less than 50% of pooled net profit;
   * no single asset contributes more than 40% of net profit.
4. **Effective information** is reported as clusters of overlapping trades across assets (same method as
   `power_review.json`), not raw trade counts.
5. **Outcome categories:**
   * **REPLICATED (supporting):** all criteria pass.
   * **NOT REPLICATED:** p > 0.01 or PF < 1.0. This is strong evidence that the BTC/ETH result was specific or lucky.
     Recommendation: stop treating BO_V3@4h as a real-money candidate. The forward account may keep running at no
     cost as monitoring.
   * **INCONCLUSIVE:** anything else.

## 5. What a result would and would not mean

* **NOT REPLICATED** would save years: it is the fastest honest way to learn that the edge probably isn't real.
* **REPLICATED would not approve anything.** Under the current gates, BO_V3@4h has already failed its development
  gates (sample size, deflated Sharpe), and cross-market data cannot retroactively change that. Using a replication as
  approval evidence would require a **new, owner-approved, pre-registered approval protocol** reviewed by an
  independent qualified person, plus every one of the 20 live requirements (including at least 60 days of approved
  prospective paper trading, testnet, compliance and independent review). That is a policy decision for you and a
  reviewer, not for this system.
* Even REPLICATED shares the 2019–2025 market history with the original result. A common-factor regime (e.g. the 2020
  and 2023–24 crypto trends) can make many coins look good together. This is why the result is labelled
  *supporting*, not *confirmatory*.

## 6. External research (prior plausibility only, to be verified by a reviewer)

Time-series momentum and trend-following effects have been reported across asset classes (e.g. Moskowitz, Ooi &
Pedersen, "Time series momentum", Journal of Financial Economics, 2012), and in cryptocurrencies specifically (e.g. Liu
& Tsyvinski, "Risks and Returns of Cryptocurrency", Review of Financial Studies, 2021). Such findings make a
breakout/trend rule *plausible*. They say nothing about this configuration's costs, frequency or concentration, and
they are not evidence for it.

## 7. Cost and effort

Free, public Binance kline data; no paid resources; roughly a day of work including the review; computation in minutes.
It does not touch the running accounts, the locked holdout or any gate.

## 8. Decision needed from you

Reply "approve the independent evidence proposal" if you want it executed exactly as written, or ask for changes
**before** any data is touched. Without approval, nothing happens.
