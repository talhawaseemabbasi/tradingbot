# Forward (prospective) experiments

Status generated 2026-12-04T21:36:40+00:00 by `scripts/experiments.py markdown` (regenerate any time; daily snapshots in `reports/research_v3/forward_daily.jsonl`).

**Evidence label: experimental paper.** These are research accounts with simulated fills on live market data, 100 USDT virtual each. They do **not** count as approved production validation, they never promote a strategy automatically, and early results are statistically meaningless. The evaluation rules are pre-registered in `config/prospective_v4.json` (human-readable: `reports/PROSPECTIVE_VALIDATION_PROTOCOL.md`; registry: `reports/EXPERIMENT_REGISTRY.json`).

## Design

* Five separate Freqtrade dry-run bots (`tradebot-exp-*` containers). Each has its own trade DB, risk state, risk configuration and frozen registry under `config/experiments/<ID>/` and `user_data/state/experiments/<ID>/`. Execution goes through the real Freqtrade + TradeMind risk-engine path (15m candles, order book prices, simulated fills, 0.1% fee).
* Each strategy entry carries a SHA-256 `frozen_hash`, and the bot refuses an edited entry. Any change becomes a new version with a new start time; start times are never moved (`reports/research_v3/forward_ledger.json`).
* Risk limits are the production paper limits (0.5% risk per trade, 1% open risk, 2 positions, 2% daily loss, 3-loss cooldown, 10% drawdown halt). The only difference is that max stop = 5% (1h) / 8% (4h), the stop distances the strategies were researched with. Position size shrinks accordingly, so the money at risk per trade is unchanged. A drawdown halt stops that account until a human reviews it, and the halt is recorded as an outcome.
* Experiment accounts cannot run live: a live process refuses them (tested). The main paper bot ignores experiment entries.
* Downtime is measured from gaps of more than 15 minutes in the 5-minute equity samples and reported per account. Host or Docker outages are also logged in `reports/ops/OUTAGES.md`.
* Dashboard: Experiments page (`/api/v3/experiments`, `/api/v3/comparison`).

| experiment | strategy (frozen) | why it is tested | started (UTC) | config hash |
|---|---|---|---|---|
| EXP_ADAPT4H_v1 | A_trend 4h {'ema': [20, 50], 'adx_min': 20, 'stop_atr': 2.0} regimes ['sideways']; C_breakout 4h {'n': 20, 'vz_min': 1.5, 'stop_atr': 3.0} regimes ['bull', 'sideways']; D_momentum 4h {'roc_n': 48, 'z_min': 2.0, 'stop_atr': 3.0} regimes ['bull']; E_pullback 4h {'rsi_pb': 50, 'tp_r': 2.5, 'stop_atr': 2.5} regimes ['bull'] | V2 ADAPTIVE@4h: regime-gated union of last-block configs; failed Holm and DSR | 2026-12-04T19:10:29+00:00 | `99dea7a2a556` |
| EXP_BO1H_v1 | C_breakout 1h {'n': 55, 'vz_min': 1.5, 'stop_atr': 2.0} | V2 C_breakout@1h: strongest raw significance (p 0.0008); failed Holm, DSR, max drawdown and regime stability | 2026-12-04T19:10:29+00:00 | `befbe78e6d6b` |
| EXP_BO4H_V3_v1 | C3_breakout 4h {'n': 20, 'exit': 'donchian_half', 'htf_trend': False, 'quality_filter': False} | V3 BO_V3@4h (added in V4): Holm-significant on both evaluation paths (corrected p 0.030, PF 2.80, DD 3.6% via Freqtrade) but INCONCLUSIVE: 143 trades < 200 and DSR fails. Different rule from EXP_BO4H_v1 (C3 breakout: 2xATR stop, Donchian-half exit, ATR filter) | 2026-12-04T20:12:46+00:00 | `04438780ddb0` |
| EXP_BO4H_v1 | C_breakout 4h {'n': 20, 'vz_min': 1.5, 'stop_atr': 3.0} | V2 C_breakout@4h: INCONCLUSIVE: too few trades (149 < 200), failed Holm and DSR; passed PF, drawdown, cost, random-entry, block, regime and pair gates | 2026-12-04T19:10:29+00:00 | `f6c83f43acfe` |
| EXP_MOM4H_v1 | D_momentum 4h {'roc_n': 48, 'z_min': 2.0, 'stop_atr': 3.0} | V2 D_momentum@4h: positive, but failed Holm and DSR | 2026-12-04T19:10:29+00:00 | `4c90ae6173be` |

## Current status (SIMULATED)

Equity is TOTAL equity (virtual balance + realized + unrealized). Freqtrade keeps 1% of the balance in reserve (`tradable_balance_ratio` 0.99); the reserve is part of equity, not a loss.

| experiment | status | days | closed / open | total equity (reserve) | net P&L USDT | fees | win rate | PF | max DD | downtime h | coverage | next checkpoint | validation status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EXP_ADAPT4H_v1 | running | 0.10 | 0 / 0 | 100.00 (1.00) | 0.000 | 0.000 | n/a | n/a | 0.00% | 0.00 | 100.00% | initial_90d (2027-03-04T19:10+00:00) | COLLECTING |
| EXP_BO1H_v1 | running | 0.10 | 0 / 0 | 100.00 (1.00) | 0.000 | 0.000 | n/a | n/a | 0.00% | 0.00 | 100.00% | initial_90d (2027-03-04T19:10+00:00) | COLLECTING |
| EXP_BO4H_V3_v1 | running | 0.06 | 0 / 0 | 100.00 (1.00) | 0.000 | 0.000 | n/a | n/a | 0.00% | 0.00 | 100.00% | initial_90d (2027-03-04T20:12+00:00) | COLLECTING |
| EXP_BO4H_v1 | running | 0.10 | 0 / 0 | 100.00 (1.00) | 0.000 | 0.000 | n/a | n/a | 0.00% | 0.00 | 100.00% | initial_90d (2027-03-04T19:10+00:00) | COLLECTING |
| EXP_MOM4H_v1 | running | 0.10 | 0 / 0 | 100.00 (1.00) | 0.000 | 0.000 | n/a | n/a | 0.00% | 0.00 | 100.00% | initial_90d (2027-03-04T19:10+00:00) | COLLECTING |

n/a = unavailable: undefined, or below the pre-registered minimum sample (win rate, PF and expectancy need >= 10 closed trades; per-trade Sharpe >= 30; daily Sharpe >= 90 days and >= 20 trades). Never shown as 0.

## How long until there is evidence? (ESTIMATES from development-period frequency, not results)

| experiment | expected trades / month | trades by day 90 | months to 30 trades | confirmatory test at | years to it |
|---|---|---|---|---|---|
| EXP_BO1H_v1 | 5.77 | ~17 | 5.2 | 420 trades | ~6.1 |
| EXP_BO4H_v1 | 2.12 | ~6 | 14.2 | 200 trades | ~7.9 |
| EXP_MOM4H_v1 | 0.88 | ~3 | 34.0 | 350 trades | ~33.1 |
| EXP_ADAPT4H_v1 | 2.88 | ~8 | 10.4 | 460 trades | ~13.3 |
| EXP_BO4H_V3_v1 | 2.18 | ~6 | 13.8 | 200 trades | ~7.6 |

90 days will produce only a handful of trades per account; day 90 is an operational review, not an approval date, and 30 trades is only a first look (non-binding futility check). See PROSPECTIVE_VALIDATION_PROTOCOL.md.

## Evaluation plan

Pre-registered in `config/prospective_v4.json` (prospective-v4.1, commit 4ed335e), before EXP_BO4H_V3_v1 started and while every account had 0 closed trades:
* exactly **one** confirmatory test per account (one-sided block bootstrap, alpha 0.01 = 0.05 / 5 accounts), at a pre-registered, power-based trade count (>= 200) and >= 90 days; no interim p-values;
* non-binding futility looks at 30 / 60 / 120 / 200 trades and day 90 (they can only argue against a strategy);
* financial acceptance at the confirmatory checkpoint: PF >= 1.5, max DD <= 10%, positive after doubled fees, pairs and quarters positive, uptime and coverage >= 95%;
* a forward PASS never approves a strategy; it can only support a request for an owner-authorized approval protocol.

*Superseded (V3, never applied, no forward trade existed when replaced; PROTOCOL_CHANGES #9):* evaluate at 90 days and 30 closed trades with a one-sided bootstrap test of 'forward mean >= 0' and 'not below 50% of the development mean'. Replaced because 30 trades gives far too little power and two tests per account without correction.

## Operational events

* EXP_BO1H_v1 2026-12-04T20:12:01+00:00 code_update: V4 maintenance restart (commit 4ed335e): live-only order journal + reconciliation added to base_strategy; dry-run behaviour proven unchanged (identical backtest trades old vs new code, reports/research_v4/equivalence.json); healthcheck added. Same DB/state, no reset; restart downtime is counted.
* EXP_BO1H_v1 2026-12-04T20:22:05+00:00 code_update: V4 restart (commit de40e27): base_strategy signal-audit fix (int(NaN) in record_signal). TradeMindV2Strategy does not call that method, so experiment trading behaviour is unchanged. Same DB/state, no reset; restart downtime counted.
* EXP_BO1H_v1 2026-12-04T21:01:11+00:00 code_update: V5 restart (commit 0c72e90): live-only order-journal safety fixes (evidence rule for not-placed, protective sells never auto-cancelled, lock, install check). Backtests of all 5 accounts identical with old vs new code (reports/research_v5/equivalence_v5.json). Same DB/state, no reset.
* EXP_BO1H_v1 2026-12-04T21:35:06+00:00 code_update: V6 restart (commit 732b927): order-journal order-history pagination guard (live-only). Backtests identical old vs new (reports/research_v6/equivalence_v6.json). Same DB/state, no reset.
* EXP_BO4H_v1 2026-12-04T20:12:01+00:00 code_update: V4 maintenance restart (commit 4ed335e): live-only order journal + reconciliation added to base_strategy; dry-run behaviour proven unchanged (identical backtest trades old vs new code, reports/research_v4/equivalence.json); healthcheck added. Same DB/state, no reset; restart downtime is counted.
* EXP_BO4H_v1 2026-12-04T20:22:05+00:00 code_update: V4 restart (commit de40e27): base_strategy signal-audit fix (int(NaN) in record_signal). TradeMindV2Strategy does not call that method, so experiment trading behaviour is unchanged. Same DB/state, no reset; restart downtime counted.
* EXP_BO4H_v1 2026-12-04T21:01:11+00:00 code_update: V5 restart (commit 0c72e90): live-only order-journal safety fixes (evidence rule for not-placed, protective sells never auto-cancelled, lock, install check). Backtests of all 5 accounts identical with old vs new code (reports/research_v5/equivalence_v5.json). Same DB/state, no reset.
* EXP_BO4H_v1 2026-12-04T21:35:06+00:00 code_update: V6 restart (commit 732b927): order-journal order-history pagination guard (live-only). Backtests identical old vs new (reports/research_v6/equivalence_v6.json). Same DB/state, no reset.
* EXP_MOM4H_v1 2026-12-04T20:12:01+00:00 code_update: V4 maintenance restart (commit 4ed335e): live-only order journal + reconciliation added to base_strategy; dry-run behaviour proven unchanged (identical backtest trades old vs new code, reports/research_v4/equivalence.json); healthcheck added. Same DB/state, no reset; restart downtime is counted.
* EXP_MOM4H_v1 2026-12-04T20:22:05+00:00 code_update: V4 restart (commit de40e27): base_strategy signal-audit fix (int(NaN) in record_signal). TradeMindV2Strategy does not call that method, so experiment trading behaviour is unchanged. Same DB/state, no reset; restart downtime counted.
* EXP_MOM4H_v1 2026-12-04T21:01:12+00:00 code_update: V5 restart (commit 0c72e90): live-only order-journal safety fixes (evidence rule for not-placed, protective sells never auto-cancelled, lock, install check). Backtests of all 5 accounts identical with old vs new code (reports/research_v5/equivalence_v5.json). Same DB/state, no reset.
* EXP_MOM4H_v1 2026-12-04T21:35:06+00:00 code_update: V6 restart (commit 732b927): order-journal order-history pagination guard (live-only). Backtests identical old vs new (reports/research_v6/equivalence_v6.json). Same DB/state, no reset.
* EXP_ADAPT4H_v1 2026-12-04T20:12:01+00:00 code_update: V4 maintenance restart (commit 4ed335e): live-only order journal + reconciliation added to base_strategy; dry-run behaviour proven unchanged (identical backtest trades old vs new code, reports/research_v4/equivalence.json); healthcheck added. Same DB/state, no reset; restart downtime is counted.
* EXP_ADAPT4H_v1 2026-12-04T20:22:05+00:00 code_update: V4 restart (commit de40e27): base_strategy signal-audit fix (int(NaN) in record_signal). TradeMindV2Strategy does not call that method, so experiment trading behaviour is unchanged. Same DB/state, no reset; restart downtime counted.
* EXP_ADAPT4H_v1 2026-12-04T21:01:12+00:00 code_update: V5 restart (commit 0c72e90): live-only order-journal safety fixes (evidence rule for not-placed, protective sells never auto-cancelled, lock, install check). Backtests of all 5 accounts identical with old vs new code (reports/research_v5/equivalence_v5.json). Same DB/state, no reset.
* EXP_ADAPT4H_v1 2026-12-04T21:35:06+00:00 code_update: V6 restart (commit 732b927): order-journal order-history pagination guard (live-only). Backtests identical old vs new (reports/research_v6/equivalence_v6.json). Same DB/state, no reset.
* EXP_BO4H_V3_v1 2026-12-04T20:14:54+00:00 note: Container tradebot-exp-bo4hv3; protocol pre-registered in commit 4ed335e (config/prospective_v4.json) before this start; frozen config_hash 04438780ddb0; confirmatory test at 200 closed trades. Startup defect: the state directory did not exist, so the bot crash-looped (sqlite 'unable to open database file') from the recorded start until the directory was created ~20:15 UTC. The start time is NOT moved; those minutes count as downtime.
* EXP_BO4H_V3_v1 2026-12-04T20:22:05+00:00 code_update: V4 restart (commit de40e27): base_strategy signal-audit fix (int(NaN) in record_signal). TradeMindV2Strategy does not call that method, so experiment trading behaviour is unchanged. Same DB/state, no reset; restart downtime counted.
* EXP_BO4H_V3_v1 2026-12-04T20:29:38+00:00 note: Correction to the previous note: the startup crash-loop (20:12:46 to about 20:14:55 UTC, ~2 min) is shorter than the pre-registered 15-minute gap threshold, so it does not appear in downtime_hours. It is disclosed here instead.
* EXP_BO4H_V3_v1 2026-12-04T21:01:12+00:00 code_update: V5 restart (commit 0c72e90): live-only order-journal safety fixes (evidence rule for not-placed, protective sells never auto-cancelled, lock, install check). Backtests of all 5 accounts identical with old vs new code (reports/research_v5/equivalence_v5.json). Same DB/state, no reset.
* EXP_BO4H_V3_v1 2026-12-04T21:35:06+00:00 code_update: V6 restart (commit 732b927): order-journal order-history pagination guard (live-only). Backtests identical old vs new (reports/research_v6/equivalence_v6.json). Same DB/state, no reset.
