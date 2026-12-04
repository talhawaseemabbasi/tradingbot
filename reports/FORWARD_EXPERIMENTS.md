# V3 forward (prospective) experiments

Status generated 2026-12-04T19:36:36+00:00 by `scripts/experiments.py markdown` (regenerate any time; daily snapshots in `reports/research_v3/forward_daily.jsonl`).

**Evidence label: experimental paper.** These are research accounts with simulated fills on live market data, 100 USDT virtual each. They do **not** count as approved production validation, they never promote a strategy automatically, and early results are statistically meaningless. 30+ closed trades and the 90-day minimum are both required before any evaluation.

## Design

* Four separate Freqtrade dry-run bots (`tradebot-exp-*` containers). Each has its own trade DB, risk state, risk configuration and frozen registry under `config/experiments/<ID>/` and `user_data/state/experiments/<ID>/`. Execution goes through the real Freqtrade + TradeMind risk-engine path (15m candles, order book prices, simulated fills, 0.1% fee).
* Each strategy entry carries a SHA-256 `frozen_hash`, and the bot refuses an edited entry. Any change becomes a new version with a new start time; start times are never moved (`reports/research_v3/forward_ledger.json`).
* Risk limits are the production paper limits (0.5% risk per trade, 1% open risk, 2 positions, 2% daily loss, 3-loss cooldown, 10% drawdown halt). The only difference is that max stop = 5% (1h) / 8% (4h), the stop distances the strategies were researched with. Position size shrinks accordingly, so the money at risk per trade is unchanged. A drawdown halt stops that account until a human reviews it, and the halt is recorded as an outcome.
* Experiment accounts cannot run live: a live process refuses them (tested). The main paper bot ignores experiment entries.
* Downtime is measured from gaps of more than 15 minutes in the 5-minute equity samples and reported per account. Host or Docker outages are also logged in `reports/ops/OUTAGES.md`.
* Dashboard: Experiments page (`/api/v3/experiments`, `/api/v3/comparison`).

| experiment | strategy (frozen) | why it is tested | started (UTC) | config hash |
|---|---|---|---|---|
| EXP_ADAPT4H_v1 | A_trend 4h {'ema': [20, 50], 'adx_min': 20, 'stop_atr': 2.0} regimes ['sideways']; C_breakout 4h {'n': 20, 'vz_min': 1.5, 'stop_atr': 3.0} regimes ['bull', 'sideways']; D_momentum 4h {'roc_n': 48, 'z_min': 2.0, 'stop_atr': 3.0} regimes ['bull']; E_pullback 4h {'rsi_pb': 50, 'tp_r': 2.5, 'stop_atr': 2.5} regimes ['bull'] | V2 ADAPTIVE@4h: regime-gated union of last-block configs; failed Holm and DSR | 2026-12-04T19:10:29+00:00 | `99dea7a2a556` |
| EXP_BO1H_v1 | C_breakout 1h {'n': 55, 'vz_min': 1.5, 'stop_atr': 2.0} | V2 C_breakout@1h: strongest raw significance (p 0.0008); failed Holm, DSR, max drawdown and regime stability | 2026-12-04T19:10:29+00:00 | `befbe78e6d6b` |
| EXP_BO4H_v1 | C_breakout 4h {'n': 20, 'vz_min': 1.5, 'stop_atr': 3.0} | V2 C_breakout@4h: INCONCLUSIVE: too few trades (149 < 200), failed Holm and DSR; passed PF, drawdown, cost, random-entry, block, regime and pair gates | 2026-12-04T19:10:29+00:00 | `f6c83f43acfe` |
| EXP_MOM4H_v1 | D_momentum 4h {'roc_n': 48, 'z_min': 2.0, 'stop_atr': 3.0} | V2 D_momentum@4h: positive, but failed Holm and DSR | 2026-12-04T19:10:29+00:00 | `4c90ae6173be` |

## Current status

| experiment | status | days | days to 90 | closed trades | open | win rate | PF | realized USDT | equity | max DD | downtime h | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EXP_ADAPT4H_v1 | running | 0.02 | 89.98 | 0 | 0 | n/a | n/a | 0.000 | 99.00 | 0.00% | 0.00 | INCONCLUSIVE - minimum observation period not reached |
| EXP_BO1H_v1 | running | 0.02 | 89.98 | 0 | 0 | n/a | n/a | 0.000 | 99.00 | 0.00% | 0.00 | INCONCLUSIVE - minimum observation period not reached |
| EXP_BO4H_v1 | running | 0.02 | 89.98 | 0 | 0 | n/a | n/a | 0.000 | 99.00 | 0.00% | 0.00 | INCONCLUSIVE - minimum observation period not reached |
| EXP_MOM4H_v1 | running | 0.02 | 89.98 | 0 | 0 | n/a | n/a | 0.000 | 99.00 | 0.00% | 0.00 | INCONCLUSIVE - minimum observation period not reached |

Undefined statistics (for example, a profit factor before any losing trade) are shown as n/a, never as 0.

## Evaluation plan (fixed now, before any forward result)

* Minimum: 90 days **and** 30 closed trades per account; until then the verdict is INCONCLUSIVE.
* Compare the realised mean trade return with the development walk-forward mean of the same strategy (one-sided bootstrap test of 'forward mean >= 0' and of 'forward mean is not below 50% of the development mean').
* Report execution quality against the research simulator for the same candles (entries matched, exit reasons).
* A good forward result can only justify a request for the owner's authorization to open the locked holdout for that frozen strategy, or a new pre-registered validation. It never directly enables real money.

## Operational events

* none recorded
