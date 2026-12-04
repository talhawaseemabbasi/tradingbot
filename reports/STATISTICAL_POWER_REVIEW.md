# Statistical power review (V5)

Read-only review of the evidence behind BO_V3@4h and of the forward validation plan. Nothing was re-optimised; no
holdout data was used. Every number comes from `scripts/v5_power_review.py` → `reports/research_v5/power_review.json`,
computed on the 143 development walk-forward trades (2019-01 → 2025-06) and Monte Carlo resamples of them. The
simulations describe what *could* happen **if** the future resembled 2019–2025. They are scenarios, not results.

## 1. What the historical trades actually show

| quantity | value | meaning |
|---|---|---|
| trades | 143 | about 1.9 per month over 6.4 years, both pairs combined |
| mean net return per trade (r, fraction of equity at 0.5% risk) | **+0.45%** | 95% block-bootstrap CI **+0.16% … +0.77%** |
| per-trade Sharpe | 0.272 | |
| win rate / profit factor | 39.9% / 2.77 | PF 95% CI **1.56 … 4.38** |
| median trade | **−0.27%** | the typical trade loses; profit comes from rare large winners |
| skew / excess kurtosis | +2.74 / +8.68 | strongly right-skewed, fat-tailed |
| lag-1 autocorrelation of trade results | 0.24 | trades cluster in trending periods |
| effective sample size | **≈ 87** (AR(1)); **88** independent time clusters | the 143 trades carry the information of roughly 87–88 independent ones |

**Dependence between BTC and ETH.** Their 4h returns correlate at **0.83**. 69% of trades overlap in time with a trade
on the other pair, and overlapping trades' outcomes correlate at **0.44**. Trading both pairs adds much less than twice
the evidence.

**Regime dependence** (net r by entry year): 2019 −1.1%, **2020 +30.1%**, 2021 −0.2%, 2022 +2.0%, **2023 +18.2%**,
**2024 +14.3%**, 2025 (5 months) +1.2%. Three years produced almost all of the profit, and two years (2019, 2021) were
flat or negative. Whether the next years resemble 2020/2023/2024 or 2021 is unknown.

## 2. Profit concentration

* The top 5 trades give 54% of net profit. Without them, expectancy falls to +0.22% and PF to 1.82; without the top 10,
  to +0.09% and PF 1.31.
* **Removing the 14 best trades (10% of all trades) makes expectancy zero.**
* "Big wins" (r ≥ 3.4%, the top 5%) arrive about **1.5 times a year**. The chance that a 90-day window contains none
  is **74%**.
* Consequence: forward results will look mediocre or negative most of the time, even if the edge is real, until a large
  trend move happens. Short observation windows are almost uninformative, and early losses are not evidence against
  the strategy (nor early wins evidence for it).

## 3. Uncertainty about drawdown and returns (scenarios, at 0.5% risk per trade)

| quantity | value |
|---|---|
| historical max drawdown | 3.6–3.7% |
| resampled max drawdown over 143 trades: median / 90th / 95th / 99th percentile | 5.1% / 7.8% / 8.9% / 11.4% |
| one year (~26 trades) if 2019–2025 repeats: 5th / median / 95th percentile return | −1.8% / +11.0% / +32.2% |
| probability of a losing year if history repeats | 9% |
| probability the 90-day / 1-year / 2-year forward result is negative, **with the full historical edge** | 33% / 9% / 2% |
| same, if the true edge is **half** the historical one | 49% / 30% / 19% |

The historical 3.6% drawdown is close to the median outcome, not a worst case. A 10% drawdown (the risk-engine halt)
happens in roughly 3% of 143-trade paths (between the 95th and 99th percentiles), even with the full historical edge.

## 4. How much of the historical edge is real? (selection bias)

BO_V3@4h is the best of a long research history: 77 registered hypotheses and 301 configurations (215 with ≥ 30 trades).
* **Deflated Sharpe:** the expected best per-trade Sharpe among 301 trials by luck alone is about **0.53**. BO_V3@4h's
  0.27 is **below** it (DSR probability 2.9e-6). On this test, its Sharpe is fully consistent with selection noise.
  It would pass only if there had been 3 or fewer trials.
* **Empirical-Bayes shrinkage** across the 215 trials (true-Sharpe dispersion 0.18 after removing sampling noise)
  gives a posterior mean Sharpe of **0.20** (SD 0.09). That is still **optimistic**: it ignores that BO_V3@4h was
  *selected* as the best of its family (winner's curse).
* **Corrected p-value:** 0.030 as computed, **0.039** under the registered Holm family (defect #11). The Monte Carlo
  error of a 5/10001 bootstrap p gives a plausible range of about 0.013–0.069. Under broader but defensible family
  definitions (including the signal study), it is about 0.056.
* **Bottom line:** a realistic prior for the true per-trade Sharpe is somewhere **between 0 and 0.2**, most plausibly
  below the historical 0.27. Planning on 0.27 would be wishful.

## 5. Power: how many trades are needed?

Trades for 80% power, one-sided alpha 0.01 (the registered per-account level), with the AR(1) autocorrelation
inflation (1.65×) and without it:

| true per-trade Sharpe | trades (independent) | trades (with autocorrelation) | years at 2.18 trades/month |
|---|---|---|---|
| 0.272 (historical) | 136 | 224 | 5.2 – 8.6 |
| 0.20 (shrunk) | 251 | 413 | 9.6 – 15.8 |
| 0.136 (half) | 543 | 894 | 21 – 34 |
| 0.10 | 1004 | 1652 | 38 – 63 |

**Minimum detectable Sharpe** (80% power, alpha 0.01, with autocorrelation): 0.41 at 100 trades, **0.29 at 200
trades**, 0.20 at 400, 0.13 at 1000. **200 trades can only detect an edge at least as large as the historical estimate**,
so reaching 200 trades guarantees nothing. The Monte Carlo with the real return distribution (block bootstrap, Newey-West
test) is a little more favourable: power at 200 trades is 95% with the full historical edge, but **23% with half of it**.

## 6. Can a better test design shorten this? (Monte Carlo, 4,000 paths per scenario)

| design | false-positive rate (no edge) | full historical edge | half edge |
|---|---|---|---|
| fixed test at 200 trades (current registration for BO4H_V3) | 0.25% | power 95%; 200 trades ≈ **7.6 y** | power **23%** |
| group-sequential, O'Brien–Fleming, looks at 50/100/150/200 | 0.25% | power 94%; expected **160 trades ≈ 6.1 y** | power 22% |
| anytime-valid mixture SPRT / confidence sequence (continuous monitoring, valid at any time) | 0.03% | median **163 trades ≈ 6.2 y** | median **606 trades ≈ 23 y** (90% reject within 1,200) |

* Valid sequential designs save **about 20%** of the time when the edge is as large as history suggests, and they allow
  early futility stops. They **cannot** turn years into months: the binding constraint is the information per trade
  (Sharpe 0.1–0.27) and the trade rate (about 2 per month), not the test procedure.
* All three designs keep their error rate (the simulated false-positive rates are at or below alpha). None of them
  changes the conclusion.
* Pooling the five forward accounts does not help BO_V3@4h: they are different, correlated rules, and a pooled test
  answers "does any of these work?", not "does this one work?".

## 7. Conclusions

1. The V4 timelines are statistically appropriate, and if anything optimistic. They assume the historical Sharpe, which
   selection bias almost certainly inflates.
2. **No scientifically defensible validation of BO_V3@4h shorter than several years exists using its own forward
   trades.** With the full historical edge: about 6 years (sequential) to 7.6 years (fixed). With a realistic shrunk edge:
   10–35 years.
3. The 200-trade minimum is a floor, not a sufficiency condition. It must not be lowered; and lowering it would not
   help, because 200 trades are already underpowered for edges below the historical estimate.
4. Faster **information** (not faster approval) can only come from genuinely new, independent data. See
   `INDEPENDENT_EVIDENCE_PROPOSAL.md`. Its strongest use is as a quick **falsification** test.
5. A sequential (anytime-valid) monitoring revision is a legitimate, modest improvement **only if adopted before forward
   data accumulate** (all accounts have 0 trades today). It is written up as a proposal in
   `PRACTICAL_VALIDATION_REVIEW.md` section 4 and needs your approval. It is not applied.
