# Prospective validation protocol (experimental paper accounts)

Machine-readable: `config/prospective_v4.json` (version `prospective-v4.1`). It was registered before EXP_BO4H_V3_v1 started, while every existing experiment account had 0 closed trades. Registry of experiments with frozen configs, hashes and start times: `reports/EXPERIMENT_REGISTRY.json`.

**Evidence label: experimental paper.** Simulated Freqtrade dry-run fills on live market data. These accounts never count as approved production validation, never promote a strategy and never enable live trading.

## 1. What counts as an observation

* The start is the time recorded once in reports/research_v3/forward_ledger.json when the account's container first runs. It is never moved or backdated. Only trades whose entry signal candle CLOSES after the start count; downloaded historical candles are never observations.
* An experiment is never reset or restarted from scratch after losses, drawdown or downtime. Container restarts keep the same database and are logged as events. A changed configuration is a NEW version with a new start.
* Equity is sampled every 5 minutes while the bot runs; a gap longer than 15 minutes counts as downtime. Downtime is reported, never removed.
* Total equity = virtual balance + realized + unrealized P&L. Freqtrade holds 1% of the balance back (`tradable_balance_ratio` 0.99); that reserve is part of equity and is never shown as a loss.

## 2. Evaluation schedule

| checkpoint | when | what happens | statistics |
|---|---|---|---|
| daily_ops | every UTC day (scheduler 00:05 summary + `make daily`) | operational | none |
| weekly_summary | Mondays 00:06 UTC | descriptive | descriptive only - no p-values |
| monthly_summary | 1st of each month 00:07 UTC | descriptive | descriptive only - no p-values |
| initial_90d | start + 90 days | operational + descriptive review | descriptive; futility check only if >= 30 closed trades |
| trades_30 | 30 closed trades | futility look (non-binding) | futility only |
| trades_60 | 60 closed trades | futility look (non-binding) | futility only |
| trades_120 | 120 closed trades | futility look (non-binding) | futility only |
| trades_200 | 200 closed trades (only where 200 < the experiment's confirmatory trade count) | futility look (non-binding) | futility only |
| confirmatory | confirmatory_trades[experiment] closed trades AND >= 90 days | confirmatory evaluation (single test) | the one pre-registered significance test + financial acceptance criteria |

Each checkpoint is evaluated **once** and appended to `reports/research_v4/checkpoint_log.json`. A Telegram alert is sent when one is reached (if Telegram is configured). The earliest evaluation date (day 90) is **not** an approval date, and 30 trades is only an initial evidence checkpoint, not proof of profitability.

## 3. Statistics: no repeated significance testing

* **One confirmatory test per experiment**, performed only when it reaches its pre-registered trade count (and >= 90 days): H0: mean net per-trade P&L (USDT, after simulated fees) <= 0; H1: > 0; one-sided circular block bootstrap p-value of the mean (block 5, 10000 draws, seed 29), the same estimator family as the research protocol.
* Confirmatory trade counts: EXP_BO1H_v1 **420**, EXP_BO4H_v1 **200**, EXP_MOM4H_v1 **350**, EXP_ADAPT4H_v1 **460**, EXP_BO4H_V3_v1 **200**. Rule: max(200, closed trades needed for 80% power at one-sided alpha 0.01 if the walk-forward per-trade Sharpe of the frozen strategy held), rounded up to a multiple of 10. Computed from development-period outputs only (reports/research_v4/time_to_evidence.json) before any forward trade was observed. 200 is the existing production minimum; larger counts avoid an underpowered test.
* Family-wise alpha 0.05 over the 5 experiments (Bonferroni) gives **alpha = 0.01 per experiment**. With a single efficacy test there is no alpha spending over looks.
* No p-value is computed or displayed before the confirmatory checkpoint.
* Futility looks at 30 / 60 / 120 / 200 trades (those below the confirmatory count) and at day 90: If the one-sided 95% upper confidence bound of the mean net per-trade P&L (same bootstrap) is below 0, the account is flagged FUTILITY: evidence of negative expectancy. Non-binding: it can only argue AGAINST a strategy, so it cannot inflate false positives. Retiring an experiment is an owner decision and is recorded.
* Display minimums: win rate, profit factor and expectancy need >= 10 closed trades; per-trade Sharpe >= 30; daily Sharpe >= 90 daily observations and >= 20 trades. Below that the dashboard shows 'unavailable' with the reason.

## 4. Financial acceptance at the confirmatory checkpoint (all must hold)

* confirmatory one-sided p <= 0.01; closed trades >= the experiment's confirmatory count (>= 200); >= 90 days
* profit factor >= 1.5; max drawdown of total equity <= 10%
* net P&L still positive after doubling the observed fees
* each pair net positive if it has >= 20 trades; >= 60% of calendar quarters positive; no market regime with >= 30 trades has a negative mean
* uptime >= 95% and decision coverage >= 95%; config intact; no unresolved incidents

**What a forward PASS means:** A forward PASS is experimental paper evidence only. It never approves a strategy, never changes the approved registry and never enables live trading. It makes the strategy a candidate the owner MAY submit to an owner-authorized frozen approval protocol (locked-holdout evaluation if still uncontaminated, approved prospective paper trial on the production paper account, independent review) - all 20 live requirements still apply.

## 5. How long will this take? (estimates, not results)

| experiment | trades/month expected (range) | trades by day 90 | months to 30 trades | months to 200 trades | confirmatory trades | months to confirmatory test | trades for 80% power (historical Sharpe / half) |
|---|---|---|---|---|---|---|---|
| EXP_BO1H_v1 | 5.77 (5.77-7.03) | ~17 | 5.2 (4.3-5.2) | 34.7 (28.5-34.7) | 420 | 72.8 (~6.1 years) | 414 / 1653 |
| EXP_BO4H_v1 | 2.12 (1.94-2.12) | ~6 | 14.2 (14.2-15.5) | 94.4 (94.4-103.3) | 200 | 94.3 (~7.9 years) | 176 / 701 |
| EXP_MOM4H_v1 | 0.88 (0.88-3.31) | ~3 | 34.0 (9.1-34.0) | 226.5 (60.4-226.5) | 350 | 397.7 (~33.1 years) | 342 / 1365 |
| EXP_ADAPT4H_v1 | 2.88 (2.88-3.79) | ~8 | 10.4 (7.9-10.4) | 69.3 (52.7-69.3) | 460 | 159.7 (~13.3 years) | 460 / 1840 |
| EXP_BO4H_V3_v1 | 2.18 (1.86-2.18) | ~6 | 13.8 (13.8-16.1) | 91.8 (91.8-107.7) | 200 | 91.7 (~7.6 years) | 136 / 544 |

Basis: trade frequency of each frozen config in (a) the development walk-forward 2019-01 -> 2025-06 and (b) a Freqtrade backtest of the exact 100 USDT account 2024-01 -> 2025-06. Power: one-sided alpha 0.01, 80% power, per-trade Sharpe of the walk-forward trades; the 'half' column assumes the true edge is half the historical one, which is plausible after selection from many configurations.

**Plain reading:** EXP_BO4H_v1, EXP_MOM4H_v1, EXP_ADAPT4H_v1, EXP_BO4H_V3_v1 trade about two or three times a month or less (EXP_MOM4H_v1 under once a month). 90 days will produce only a handful of trades each (about 3-9 for the 4h strategies, ~17 for the 1h breakout), far too few to say anything about profitability. Every confirmatory test is years away: about 7-8 years for the two 4h breakouts at their current pace, about 6 years for the 1h breakout, and over a decade for the momentum and adaptive accounts. If the true edge is half the historical one, even these counts are underpowered. Statistics cannot substitute for observation time; the honest expectation is that forward evidence alone will not validate any of these strategies soon.

