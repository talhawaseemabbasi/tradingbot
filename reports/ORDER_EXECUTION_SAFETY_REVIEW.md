# Order execution safety review (V5)

This is a critical review of the V4 client-order-id and reconciliation implementation (`backend/trademind/ft/order_journal.py`,
`base_strategy._live_reconcile`) before any real-money use. **Two real safety defects were found and fixed** (items 1
and 7), plus three hardening changes. All of it applies to **live** mode only. Backtests of all 5 experiment accounts
produce identical trades before and after the changes (`reports/research_v5/equivalence_v5.json`). 36 adversarial tests
cover this module (`tests/test_order_reconciliation.py`).

| # | question | finding | V5 action | test |
|---|---|---|---|---|
| 1 | Can an order lookup temporarily return "not found" after an ambiguous timeout? | **Yes, and V4 trusted it too early.** V4 declared an order `not_placed` after two "not found" answers 60 s apart. Binance's receive window (10 s) bounds when a request can be *accepted*, but not when an accepted order becomes *visible* to queries; under load, visibility can lag. A wrong `not_placed` would unblock entries while an unknown position exists | `not_placed` now needs **≥ 3 not-found lookups, each ≥ 60 s apart, spanning ≥ 5 min**, **and** an independent check of the account's order history (`fetch_orders` / allOrders since the submission) showing no order with that client id. If the history is unavailable the order stays uncertain; if the history lists it while lookups say "not found", it escalates to a human | `test_order_never_reached_exchange_is_resolved_only_on_converging_evidence`, `test_a_single_not_found_never_proves_failure_delayed_visibility`, `test_order_history_listing_the_order_contradicts_not_found_and_escalates`, `test_unavailable_order_history_keeps_entries_blocked` |
| 2 | Delayed visibility / delayed execution reports | covered by #1; an order that appears later is handled by its real state (tracked, orphan fill or orphan open) | — | `test_a_single_not_found_never_proves_failure_delayed_visibility` |
| 3 | Partial fills | tracked orders: Freqtrade manages partial positions. Orphan **entry** partly filled: remainder cancelled, filled part → `orphan_fill`, entries blocked, operator alerted | unchanged | `test_partial_fill_on_orphan_is_cancelled_and_escalated` |
| 4 | Duplicate requests | never resent: Freqtrade has no retry on `create_order`, and the journal refuses a reused client id. A retried **entry** is blocked while any order is uncertain | unchanged | `test_timeout_is_ambiguous_never_retried_and_blocks_entries`, `test_duplicate_client_order_id_is_never_sent_twice` |
| 5 | Concurrent submissions | Freqtrade's REST API thread (force entry/exit) can submit while the main loop does. V4's journal shared one SQLite connection without a lock | **re-entrant lock** around all journal reads and writes; client ids are random UUIDs (no collisions) | `test_concurrent_submissions_get_unique_ids_and_complete_journal` (8 threads × 25 orders) |
| 6 | Protective exits during database failures | if the journal can't be written, an **entry is refused** but an **exit/stop is still sent** (a position must stay exitable). Duplicate exits can't oversell: on **spot**, the exchange rejects a sell larger than the free coin balance, and a resting sell locks those coins | documented and tested with balance enforcement | `test_journal_database_failure_refuses_entries_but_still_sends_exits`, `test_protective_exit_during_journal_outage_cannot_oversell_on_spot` |
| 7 | Could reconciliation cancel a **protective** order? | **Yes, a V4 defect.** Any resting order unknown to Freqtrade was auto-cancelled, including an exchange **stop-loss or exit** whose confirmation was lost. That would have removed a position's only protection | only orphan **entry** (buy) orders are auto-cancelled. A resting **sell** unknown to Freqtrade is **kept** → `orphan_protective`: entries blocked, operator alerted after 30 min. When Freqtrade adopts it (`handle_onexchange_order`) it becomes `tracked` | `test_orphan_resting_stop_loss_is_never_cancelled`, `test_orphan_resting_exit_adopted_by_freqtrade_becomes_tracked`, `test_orphan_open_entry_is_still_cancelled` |
| 8 | Unexpected account balances | every 15 min (live): open orders and balances vs the trade DB. A finding must persist over two checks before it halts entries (no false halt while an order is filling) | unchanged | strategy-level tests; `unexpected_balance` alert |
| 9 | Restart reconciliation | rows still `sending` at startup → `ambiguous` → reconciled by the rules above; Freqtrade refreshes its own known orders | unchanged | `test_restart_during_submission_marks_order_ambiguous_and_blocks` |
| 10 | Is the live reconciliation actually on the production path? | verified by driving **Freqtrade's real `Binance.create_order` and `create_stoploss`** (offline, real Freqtrade code, a stub only at the network layer): entries, exits, emergency market exits and exchange stops all pass through the journal with our client id. Freqtrade assigns its ccxt client only once (`Exchange.__init__`) | **new runtime guard:** if the journal wrapper is no longer the function Freqtrade calls (e.g. a replaced client), new entries are blocked (`order_journal_not_installed_on_exchange_client`) | `test_freqtrade_production_order_paths_go_through_the_journal`, `test_strategy_blocks_entries_if_the_journal_wrapper_is_missing`, `test_is_installed_detects_a_replaced_client_method` |
| 11 | Emergency exits | Freqtrade's force/emergency exits use `create_order` (market sell) → journaled as `exit`; never blocked by the journal | — | `test_emergency_market_exit_is_journaled_as_exit` |
| 12 | Manual fallback | every unresolved case blocks new entries and alerts (`ACTION REQUIRED`). `tm.py --mode live orders` lists them; `resolve-order` records the operator's verified decision. Runbook section 3 | unchanged | — |

## Residual production risks (not solvable offline)

* **Unverified against a real exchange:** the testnet run (owner keys needed) and a supervised minimal-capital live
  drill. Freqtrade's own live order loop, its exchange-stop replacement and its adoption of unknown orders have only been
  verified by reading the code and by offline tests.
* **The testnet checks cover ccxt plus the journal, not the Freqtrade process** (Freqtrade has no Binance testnet mode).
* **Exchange-side semantics can change:** error codes, order-history retention, receive-window behaviour. The
  conservative defaults (block and ask a human) protect against this, at the cost of more manual interventions.
* **Entries blocked for long periods** after an outage until reconciliation converges (at least 5 minutes per uncertain
  order). This is intended.
* An `orphan_protective` sell and Freqtrade's own new stop for the same position can't both rest (the coins are locked),
  so Freqtrade's stop placement fails until it adopts the orphan. Entries stay blocked meanwhile, and the operator is
  alerted.

---

# V6 update: testnet failures resolved, full order-path coverage

## The three testnet issues (owner's run 2026-12-04 21:01 UTC; original report preserved)

| issue | root cause (verified with exchange evidence) | fix | result (run 21:15–21:21 UTC) |
|---|---|---|---|
| A. `min_notional_rejected: InvalidOrder` | The test order (0.00001 BTC at **0.5 × last price**) violated Binance's **PERCENT_PRICE_BY_SIDE** filter (`bidMultiplierDown` 0.5 × the 5-minute average price), so Binance answered `Filter failure: PERCENT_PRICE_BY_SIDE`, not NOTIONAL. The check correctly refused to pass it. A correctly built order (0.9 × average price, minimum lot) is rejected `{"code":-1013,"msg":"Filter failure: NOTIONAL"}`, which ccxt raises as **BadRequest** (so an error class name alone proves nothing) | the order is constructed so only NOTIONAL can fail; the check passes only on code -1013 + NOTIONAL. The duplicate-id check likewise requires -2010 "Duplicate order sent." | PASS (-1013 NOTIONAL; -2010 Duplicate) |
| B. `cleanup incomplete: InvalidOrder` | Read-only reconciliation (`reports/testnet/testnet_reconcile_20261204T2111Z.json`): no open orders, no locked funds, **zero testnet fees**. The exit sold `filled × 0.998` (a fee guess) = 0.0001597, rounded **down** to 0.00015, leaving **0.00001 BTC (~0.48 USDT)**: one lot step, below the 5 USDT minimum notional. Cleanup then asked ccxt to round 0.00000999 BTC, and **ccxt raised InvalidOrder locally** (below the minimum precision). It was not an exchange rejection, and nothing was oversold or left open | the exit sells the exact test-generated net position (fills minus actual base fees, plus earlier test dust), rounded down; cleanup touches only `tmtest`/`tmtn-` orders, never raises on dust, classifies the residual as `clean`/`dust_only`/`unresolved`, and `all_passed` (and the live preflight) require `clean` or `dust_only` | cleanup **clean**: the earlier 0.00001 BTC dust was absorbed (0.00017 sold); remaining test exposure **0**; open test orders **0** |
| C. 24-second run vs a 5-minute rule | The check called `reconcile()` with **simulated timestamps** (+61/+122/+183/+365 s) while only 12 s of real time passed. Production always uses the real clock (the bot loop's current time), so production could not resolve early; but the test did not prove real elapsed-time behaviour | the check now waits **real** time; `--simulated-clock` exists only for development and can never satisfy the live guard. Order-history pagination: a full page (1,000 orders) now means "cannot prove absence" | PASS on the real clock: states `not_found_once → not_found_once → not_found_once → not_placed`, 365 s elapsed, order history checked |

## Coverage of Freqtrade's order paths

✓ = verified; — = not applicable. "Offline" = Freqtrade's real code or the strategy with an exchange stub; "testnet" =
ccxt + journal against Binance's sandbox; "live Freqtrade" = never run (needs a supervised live drill, i.e. real money
and full authorization).

| path | journal / risk control | offline | testnet | live Freqtrade |
|---|---|---|---|---|
| entry order (`execute_entry` → `create_order`) | client id + write-ahead journal; entries blocked while any order is uncertain; risk gate before every entry | ✓ (real `Binance.create_order`) | ✓ | unverified |
| normal exit (`execute_trade_exit`) | journaled as `exit`; never blocked | ✓ | ✓ | unverified |
| emergency / force exit (market) | journaled as `exit`; never blocked | ✓ | ✓ (market exit) | unverified |
| exchange stop-loss (`create_stoploss`) | journaled as `stoploss`; an unknown resting stop is **never auto-cancelled** | ✓ (real `create_stoploss`) | ✓ (stop-limit rests) | unverified |
| stop-loss replacement (Freqtrade cancels and re-creates) | the new stop is journaled; if its confirmation is lost it is found and kept (`orphan_protective`), entries blocked, operator alerted | logic ✓ | partly | unverified |
| order refresh / status updates | Freqtrade's own `fetch_order`; the journal is not involved | upstream | ✓ (lookups) | unverified |
| client order identifiers | `tm-` + 24 hex, ≤ 36 characters, unique; reuse refused | ✓ | ✓ (exchange echoes it) | unverified |
| persistent order intents | risk-engine intents: one per pair; unresolved → all entries blocked | ✓ | — | unverified |
| partial fills | tracked: Freqtrade; orphan: cancel remainder + escalate | ✓ | — | unverified |
| unknown order state | blocked until converging evidence or operator resolution | ✓ | ✓ | unverified |
| duplicate requests | never resent; the exchange rejects a duplicate open client id | ✓ | ✓ (-2010) | unverified |
| concurrent submissions | journal lock; unique ids | ✓ (8 threads) | — | unverified |
| unexpected cancellations | handled by state on lookup; a missing exchange stop for more than 10 min halts entries | ✓ | — | unverified |
| exchange timeouts | `ambiguous` → lookup-based resolution, never resent | ✓ | ✓ (real-clock) | unverified |
| wallet synchronisation / unexpected balances | 15-min balance and open-order check with a two-observation rule → halt + alert | ✓ | — | unverified |
| unknown exit fills | wait for Freqtrade's `handle_onexchange_order` (30 min), then escalate | ✓ | — | unverified |
| restart recovery | `sending` → `ambiguous` at startup; Freqtrade refreshes its known orders; risk engine reconciles before the first entry | ✓ | — | unverified |
| database failures | entry refused if the journal can't be written; exits still sent; spot balance prevents overselling | ✓ | — | unverified |
| kill switch / emergency stop | new entries blocked; exits and exchange stops untouched (RUNBOOK table) | ✓ | — | unverified |

**Not claimed:** automatic recovery cannot resolve every exchange failure. Contradictory exchange records, lookups
failing for 30+ minutes, unknown fills and protective orders of unknown origin always go to a human (`ACTION
REQUIRED`), with `tm.py orders` / `resolve-order` as the manual fallback. No unsupported Freqtrade testnet override
was used. Freqtrade's complete live loop against a real exchange remains **unverified** until a supervised
minimal-capital drill, which requires all 20 live requirements and your explicit authorization.
