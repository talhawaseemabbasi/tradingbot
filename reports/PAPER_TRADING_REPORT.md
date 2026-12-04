# Paper-trading report

Generated 2026-12-04T19:36 UTC from `user_data/state/paper/` (simulated fills against the live order book; **not real money**).

| Item | Value |
|---|---|
| Initial virtual balance | 100 USDT (`dry_run_wallet`; 99 USDT tradable at `tradable_balance_ratio` 0.99) |
| First / last equity sample | 2026-12-04T10:42:29 / 2026-12-04T19:35:41 |
| Current equity | 99.0 USDT |
| Completed paper trades | 0 |
| Open paper trades | 0 |
| Simulated net P&L | 0.0000 USDT |
| Fees (simulated) | 0.0000 USDT |
| Decisions logged | 18 (2026-12-04T10:42 → 2026-12-04T19:30) |
| Shadow-strategy signals logged | 0 |
| Continuous days / outages > 1h | 0.01 / 0 |
| Active halts | none |

Most frequent decisions:

- ["HOLD", "no_validated_strategy:remain_in_cash"]: 16
- ["SUSPEND", "risk:kill_switch_engaged"]: 2

Recent critical events:

- none

## Validation status

**PENDING.** No strategy passed historical validation, so there is no production strategy to validate prospectively. The bot holds cash; inactivity is not evidence of profitability. The 90-day prospective trial starts only after a strategy passes research gates and is approved by the owner. Shadow strategies are logged from 2026-12-04 to build untouched prospective evidence for future research.

