# Risk management

The risk engine (`backend/trademind/risk/`) is independent of every strategy and model. It runs inside
Freqtrade's actual entry path (`custom_stake_amount` → `confirm_trade_entry`). Freqtrade calls both for
strategy signals **and** for force-entry API, Telegram or UI requests (verified in the 2026.11 source). Both callbacks
catch every exception and reject, because Freqtrade's own wrappers fail open.

## Paper limits (`config/risk.example.json`)
These are initial research settings, not guaranteed maximum losses. Gaps, failed stops and exchange outages can
exceed them.

| Field | Value | Meaning |
|---|---|---|
| `risk_per_trade_frac` | 0.005 | loss at the stop, including round-trip costs, as a fraction of equity |
| `max_open_risk_frac` | 0.01 | sum of open trades' risk-at-stop |
| `correlation_groups` / `max_group_open_risk_frac` | BTC+ETH, 0.01 | correlated pairs share one risk budget (assumes correlation = 1) |
| `daily_loss_limit_frac` | 0.02 | UTC-day loss (realized + unrealized, net of fees) → halt until the next UTC day |
| `max_drawdown_frac` | 0.10 | from the persisted high-water mark → **critical halt; human reset required** |
| `max_open_trades` | 2 | one position per pair |
| `consecutive_loss_limit` / `cooldown_minutes` | 3 / 1440 | loss-streak cooldown (derived from the trade DB, restart-safe) |
| `max_trade_exposure_frac` / `max_portfolio_exposure_frac` | 0.5 / 1.0 | notional caps; no leverage |
| `fee_reserve_frac` | 0.01 | cash held back for fees |
| `min_stop_frac` / `max_stop_frac` | 0.004 / 0.03 | allowed stop distances (3% = hard backstop) |
| `costs.*` | 0.10% fee + 0.02% half-spread + 0.03% slippage per side | used in sizing and entry thresholds |
| `max_candle_delay_seconds` | 600 | data older than this blocks entries |
| `max_model_age_hours` | 72 | stale model blocks entries |
| `max_spread_frac` | 0.002 | wider observed spread blocks entries |
| `max_entry_order_age_minutes` | 30 | pending entry older than this blocks new entries |
| `approval_ttl_seconds` | 900 | sizing approval must be confirmed within this time |
| `stake_tolerance_frac` | 0.02 | confirm rejects stakes > approval + 2% (Freqtrade can bump stakes +30% to meet minimums) |
| `balance_tolerance_frac` | 0.01 | live balance reconciliation tolerance |
| `allow_force_entry` | false | force entries without a strategy signal are rejected |
| `daily_loss_requires_human_reset` | false | if true, the daily-loss halt also needs a human reset |
| `live_max_capital` / `live_max_loss_tolerance` | null | **live only**: owner-chosen capital cap and absolute loss tolerance |

## Position sizing
`stake = min(risk_budget / (stop + round-trip costs), cash × 0.99, 50% equity, remaining exposure)`. The amount is
rounded **down** to the lot step. If it falls below the exchange minimum, the trade is skipped. It is never rounded up.

## Entries are blocked when
The kill switch is engaged, any halt is active, a cooldown is running, state is not reconciled, balances are
inconsistent, an order state is unknown or a pending entry is stale, an intent is unresolved, max positions are open,
there is no strategy signal (force entry), the entry tag is unexpected, data is stale, the model is invalid or stale,
the exchange API is unhealthy, the spread is too wide, the stop is out of bounds, the sizing caps are hit, the
approval has expired, or the requested stake is above the approval. `shadow_only` bots never enter.

## Exits are never blocked
Suspensions block **new** entries only. Pending entry orders are cancelled. Open positions keep their exchange stop
(re-placed by Freqtrade), the gap exit, take-profit and time-limit exits. Nothing liquidates automatically on error.

## Restart safety
State lives in `risk_state.sqlite` (WAL). On start, intents are reconciled against Freqtrade's trade DB (and, in
live mode, exchange open orders and balances). Entries stay blocked until reconciliation passes. Unknown exchange orders or
unexpected positions raise a critical halt that needs human review.

## Changing limits
Limits are never changed automatically. A live change requires editing `config/risk.live.json`, which changes the
activation fingerprint and therefore requires a new `make live` activation by the owner.
