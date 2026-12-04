# Exchange execution reliability (V3 audit)

This document covers how TradeMind behaves when exchange execution goes wrong. Each claim below is backed by a test
in `tests/test_exchange_reliability.py`, `tests/test_strategy_adapter.py` or `tests/test_risk_engine.py`. Behaviour
that can only be verified on a real exchange API is marked **PENDING (testnet)**; see `docs/TESTNET_SETUP.md`.

## Findings from the Freqtrade 2026.11 source (pinned image)

| behaviour | finding | consequence for TradeMind |
|---|---|---|
| order creation retries | `Exchange.create_order` has **no** `@retrier`. A timeout raises `TemporaryError` once. | No duplicate orders from automatic retries. But after a timeout, the order's outcome is **unknown** (the exchange may have accepted it). |
| client order id | Freqtrade sends **no** `clientOrderId`. ccxt generates a random one that Freqtrade does not record before sending. | An ambiguous order cannot be looked up by client id after a crash. TradeMind must detect it some other way and fail closed. |
| stop placement (V3 defect, fixed) | `stoploss_from_open()` with the fee-inclusive `current_profit` placed every stop about 2 × fee (~30 bp) tighter than sized. | Fixed with `stoploss_from_absolute(open × (1 − stop))`. Regression tests cover it. Parity is now 99.2% of entries matched (`reports/EXECUTION_PARITY_REPORT.md`). |
| exchange stops | `stoploss_on_exchange: true`, stop-limit at a 0.99 limit ratio, `cancel_open_orders_on_exit: false` | Exchange stop orders survive a bot crash or stop. A stop-*limit* may not fill in a fast gap, so the bot-side `stop_gap_exit` (a market exit once price is through the stop) is the second layer. |
| fail-open callbacks | `custom_stake_amount` / `confirm_trade_entry` return defaults on exceptions | Already handled in V1: every TradeMind callback catches all exceptions and rejects. |

## Failure modes and responses

| failure | response | test |
|---|---|---|
| duplicate entry (second confirm before the first trade is recorded) | rejected by the pending intent for that pair | `test_second_confirm_for_same_pair_is_rejected_while_first_is_pending`, `test_duplicate_order_prevention` |
| order timeout / unknown outcome (live) | the intent stays `submitted`. After `max_entry_order_age_minutes` (30) with no trade or order, it becomes `unresolved`, a critical event is logged and **all entries are blocked** until a human resolves it and the bot reconciles | `test_live_ambiguous_order_timeout_becomes_unresolved_and_blocks_all_entries` |
| the same in dry-run | released (no exchange state can exist) | `test_dry_run_ambiguous_intent_is_released_not_blocking` |
| crash between confirm and order | on restart, entries stay blocked until reconciliation. In live, unresolved intents stay blocking | `test_restart_reconciliation_resolves_dry_run_intents`, `test_restart_reconciliation_live_unresolved_blocks` |
| unknown open order on the exchange (live) | reconciliation issue, critical halt | `test_live_reconciliation_detects_unknown_orders` |
| unexpected balance or position (for example, a timed-out market order that actually filled) | reconciliation issue, critical halt (dust ignored) | `test_live_reconciliation_detects_unexpected_position` |
| exchange unreachable at reconciliation | fail closed: not reconciled, entries blocked | `test_live_reconciliation_fails_closed_when_exchange_unreachable` |
| partial fill, then cancel | intent marked from the filled amount; risk counts the filled position | `test_partial_fill_then_cancel_marks_intent` |
| pending (unfilled) entry | counts toward exposure and position limits | `test_pending_entry_counts_toward_exposure_and_limits` |
| disconnection / no order book | entries blocked; stop management and `stop_gap_exit` still work on the last price | `test_exchange_disconnection_blocks_entries_but_protective_exits_still_work`, `test_exchange_connectivity_loss_is_recorded_once` |
| stale market data | entries blocked | `test_stale_candle_blocks`, `test_stale_data_blocks` |
| kill switch / emergency stop | entries blocked, pending entries cancelled, exits and stops stay managed. `make emergency-stop` also stops the experiment bots | `test_kill_switch_blocks_and_cancels_pending_entries` |
| experiment account started in live mode | refuses (process block, no strategies) | `test_experiment_account_refuses_to_run_live` |
| Freqtrade upgrade adds create_order retries or client ids | test fails (pinned behaviour) | `test_freqtrade_does_not_retry_order_creation_on_timeout`, `test_freqtrade_sends_no_deterministic_client_order_id` |

## Not verifiable offline: PENDING (testnet)

* Exchange rejection of duplicate client ids, lookup by client id, stop-limit acceptance and min-notional
  rejection (`make testnet-check`).
* Real partial-fill sequences and stop-limit behaviour in fast markets. The testnet cannot show these
  realistically either. They are covered only by the defensive rules above.

## Recommended before any live use (open items)

1. A deterministic client order id per intent, written to the intent store **before** sending (Freqtrade would need
   `_get_params` patched or a custom exchange subclass). Recovery after a timeout could then query by client id
   instead of blocking for a human.
2. A testnet run of `make testnet-check` with results committed.
3. Live reconciliation drill on the testnet: kill the bot between order send and fill, restart, check that entries
   are blocked and that `tm.py` resolution works.
