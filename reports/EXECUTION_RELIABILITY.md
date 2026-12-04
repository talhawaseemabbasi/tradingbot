# Execution reliability: order submission, ambiguity and reconciliation (V4, amended in V5 and V6)

> **V6 status:** Binance spot testnet **PASSED** (all 11 checks, real-clock reconciliation, cleanup clean; run 2026-12-04 21:15–21:21 UTC). Freqtrade's live loop is still **unverified** (no supported testnet mode). Full path-by-path coverage: `ORDER_EXECUTION_SAFETY_REVIEW.md` (V6 section).

> V5 amendments (`reports/ORDER_EXECUTION_SAFETY_REVIEW.md`): stricter evidence before `not_placed`; protective sells are never auto-cancelled; journal lock for concurrent submissions; runtime check that the wrapper is installed.

Scope: what happens between "the strategy wants an order" and "the exchange's records agree with ours", in **live**
mode. Paper and experiment accounts use Freqtrade's simulated fills and never send exchange orders, so none of
this runs there. That was verified by identical backtest trades with the old and new code
(`reports/research_v4/equivalence.json`). Nothing in this report has been exercised against a real exchange yet;
see section 5.

## 1. Facts about the order path (verified in code: Freqtrade 2026.11, ccxt 4.5.94)

| fact | consequence |
|---|---|
| Freqtrade's `create_order` has **no retry**; `create_stoploss` neither | a timeout never causes a blind resend (pinned by a test) |
| Freqtrade passes **no client order id**; ccxt invents a random one | before V4 an order whose response was lost could not be looked up |
| Binance `newClientOrderId` is unique only among **open** orders | a resent market order would NOT be rejected, so resending is never safe |
| Binance rejects requests older than `recvWindow` (ccxt default 10 s) | after the window, "no order with this client id" is a definitive answer |
| Binance can look up an order by `origClientOrderId` (ccxt `fetch_order(..., {"origClientOrderId": id})`) | ambiguity can be resolved from the exchange's own records |
| Freqtrade's `handle_onexchange_order` adopts unknown **exit** fills for trades it knows | orphan exit fills usually self-heal; orphan **entry** fills do not |
| Spot, long-only: a sell can never exceed the coins held | a duplicated exit cannot create a short or new exposure |

## 2. What V4 added: write-ahead order journal (`backend/trademind/ft/order_journal.py`)

Installed only in live mode (`base_strategy.bot_start`). It wraps the ccxt client that Freqtrade uses for entries,
exits and exchange stop-losses:

1. **Before sending:** a TradeMind client id (`tm-` plus 24 hex characters, Binance format, 36 characters or fewer)
   is written durably (SQLite, WAL, synchronous=FULL). If that write fails, an **entry is not sent** (fail closed);
   an exit or stop **is** sent, because a position must stay exitable, and entries become blocked.
2. **After sending:** the outcome is recorded as one of:
   * `acknowledged` (with the exchange id);
   * `rejected` (the exchange explicitly answered with an error);
   * `ambiguous` (timeout, network error, unparseable response, duplicate-id error, or a crash before the response;
     rows still in `sending` at startup become `ambiguous`).
3. **Reconciliation, every bot loop (live):** each uncertain row is looked up by client id and never resent.
   * **(V5)** Not found on at least 3 lookups (each at least 60 s apart, spanning at least 5 min) **and** absent from the account's order history → `not_placed`. The matching entry
     intent is cancelled and entries resume automatically.
   * Found and known to Freqtrade → `tracked`.
   * Found, unknown to Freqtrade, still **open**: an **entry** is cancelled automatically → `orphan_cancelled`; **(V5)** an exit/stop is never cancelled → `orphan_protective`
     if nothing filled.
   * Found with a fill, unknown to Freqtrade → entry: `orphan_fill` (blocked, critical alert); exit or stop:
     `await_freqtrade` for 30 minutes (Freqtrade normally adopts it), then `orphan_fill`.
   * Lookup failing (exchange down) → stays `ambiguous`; after 30 minutes a critical alert; never resent.
4. **Every 15 minutes (live):** open orders and balances are compared with the trade DB, and every open trade is
   checked for its exchange stop. A finding must appear on **two consecutive checks** before it halts entries and
   alerts the operator; this avoids false halts while an order is filling.
5. **Entries are blocked** while any row is `ambiguous`, `not_found_once`, `await_freqtrade`, `orphan_open` or
   `orphan_fill`, or while the journal is degraded. Exits and stops are never blocked.

## 3. Scenario coverage

Tests: `tests/test_order_reconciliation.py` (24), `tests/test_exchange_reliability.py` (10), plus existing risk and
adapter tests.

| scenario | behaviour | automatic? | test |
|---|---|---|---|
| order submitted, confirmation lost | lookup by client id → tracked / orphan handling | yes, except orphan fills | `test_lost_confirmation_of_a_filled_entry_becomes_orphan_fill_and_stays_blocked` |
| exchange timeout, order never arrived | `not_placed` after 2 lookups; intent cancelled; entries resume | **yes** | `test_order_never_reached_exchange_is_resolved_automatically_after_two_lookups`, `test_live_reconcile_cancels_intent_when_exchange_proves_entry_never_placed` |
| duplicate network request | never resent; the journal refuses a reused client id | yes | `test_timeout_is_ambiguous_never_retried_and_blocks_entries`, `test_duplicate_client_order_id_is_never_sent_twice`, `test_freqtrade_does_not_retry_order_creation_on_timeout` |
| partial execution (tracked order) | Freqtrade manages the partial position and its stop | yes (Freqtrade) | existing adapter tests |
| partial execution (orphan) | remainder cancelled; filled part → `orphan_fill`, blocked | cancel yes; position: manual | `test_partial_fill_on_orphan_is_cancelled_and_escalated` |
| unexpected cancellation | no fill → harmless; tracked stop cancelled → Freqtrade re-places it, and a missing stop for more than 10 min halts entries | yes | `test_unexpected_cancellation_after_acknowledgement_with_no_fill_is_harmless` |
| exchange disconnection | entries blocked (stale data / API health); lookups retried; alert after 30 min | yes | `test_exchange_disconnection_blocks_entries_but_protective_exits_still_work`, `test_lookup_failure_never_resends_and_alerts_after_threshold` |
| Docker restart during submission | `sending` → `ambiguous` at startup → reconciled | yes | `test_restart_during_submission_marks_order_ambiguous_and_blocks` |
| database interruption before send | entry refused (not sent); exits still sent; entries blocked | yes (fail closed) | `test_journal_database_failure_refuses_entries_but_still_sends_exits` |
| database interruption after send | order returned to Freqtrade (never hidden); entries blocked | yes (fail closed) | `test_journal_failure_after_acknowledgement_never_hides_the_order` |
| unknown order status | entries blocked until lookups resolve it or an operator does | partly | `test_cancel_failure_on_orphan_open_order_keeps_entries_blocked` |
| filled exit unknown to Freqtrade | waits for Freqtrade to adopt it, then escalates | usually | `test_filled_exit_unknown_to_freqtrade_waits_for_adoption_then_escalates`, `..._never_adopted_escalates_after_grace` |

## 4. What still needs a human (by design)

* **Orphan entry fill:** coins bought that Freqtrade does not track. A position without TradeMind's stop management
  must not be silently adopted or blindly sold. Entries stay blocked and a critical alert is sent. Runbook section 3.
* **Orphan order that could not be cancelled**, **"acknowledged but not found"** inconsistencies, lookups failing for
  more than 30 minutes, a degraded journal, and a balance mismatch or missing exchange stop that persists over two
  checks.
* Resolution: `docker compose exec tradebot python scripts/tm.py --mode live orders` to list rows, then
  `scripts/tm.py --mode live resolve-order <client id>` (interactive; requires a written note of what was verified on
  the exchange and a typed confirmation). Intents: `resolve-intent`.

## 5. Not yet verified, and what each test layer covers

| component | offline tests | testnet (`make testnet-check`) | still unverified |
|---|---|---|---|
| journal and reconciliation logic | yes (fake exchange) | **yes**, against real Binance API semantics via ccxt: client id round trip, never-placed resolution, orphan cancel | — |
| Binance order semantics (min notional, duplicate id, lookup by id, stop-limit, market exit) | — | yes | real-market liquidity and slippage |
| journal installed in a **live Freqtrade process** (wrapping Freqtrade's own ccxt instance) | partly (strategy-level tests) | no: Freqtrade has no Binance testnet mode | yes |
| Freqtrade live order loop (`execute_entry`/`exit`, order refresh, timeouts) | upstream tests only | no | yes |
| Freqtrade `stoploss_on_exchange` placement, replacement and handling of cancelled stops | config pinned | stop-limit order type only | yes |
| Freqtrade wallet sync and `handle_onexchange_order` adoption | — | no | yes |
| restart reconciliation against real exchange state | logic tested | partly | yes |

The testnet is **not** production-path verification. The remaining items can only be verified by a supervised live
run with minimal capital. That is a real-money action, so it requires all 20 live requirements and the owner's
explicit authorization (`docs/LIVE_CHECKLIST.md`). The status today: **testnet PENDING** (it needs owner-created
testnet keys); keyless sandbox endpoint check **passed** (`reports/testnet/testnet_public.json`).

## 6. Other hardening in V4

* `config.live.example.json` now sets `options.adjustForTimeDifference = true` (ccxt syncs to Binance server time). The
  host clock was measured at +0.002 s against time.apple.com. The testnet's apparent −1.8 s offset is server-side or
  network latency.
* The live preflight now refuses to start unless `reports/testnet/testnet_check.json` shows a completed run with all
  11 required checks passing (`live_guard.REQUIRED_TESTNET_CHECKS`).
