# Binance Spot Testnet: setup and execution checks (test funds only, never real money)

**In 6 steps:** (1) open https://testnet.binance.vision → (2) log in → (3) generate an HMAC key → (4) put it in
`.env.testnet` → (5) `make testnet-public` → (6) `make testnet-check`. Details below. Testnet access depends on
Binance's own terms and your eligibility; if the site is unavailable to you, stop there and tell me. Never use a
real (mainnet) key for any of this.

**Status: PENDING.** The checker, its safety guards and the keyless sandbox check exist and work
(`reports/testnet/testnet_public.json`: endpoints `https://testnet.binance.vision/api/v3`, reachable). The
order-placing checks have **not** run, because they need testnet API keys that only you can create.
**Never paste keys into a chat, an issue, a log or a commit.** The live preflight refuses to start until a complete,
fully passing testnet run is recorded.

## What the testnet proves, and what it does not

The checks use **ccxt directly in sandbox mode**, plus TradeMind's own order journal, against the real Binance API
with worthless balances. Freqtrade 2026.11 has no supported Binance testnet mode (`supports_demo_trading = False`),
and pointing Freqtrade at testnet URLs through `ccxt_config` overrides is unsupported upstream, so it is
deliberately not offered.

| verified by `make testnet-check` | NOT verified (only a supervised live run can do this) |
|---|---|
| Binance order semantics: min-notional rejection, duplicate client id rejection, lookup by client id, stop-loss-limit orders resting, market exit | Freqtrade's live order loop (`execute_entry`/`execute_trade_exit`, order refresh, timeouts) |
| TradeMind's order journal: client id round trip, automatic `not_placed` resolution, automatic cancellation of an orphan open order | the journal installed inside a running Freqtrade process |
| account can trade spot | Freqtrade's `stoploss_on_exchange` placement and replacement, wallet sync, adoption of unknown exit fills |
| | real liquidity, fills and slippage (the testnet's are not realistic) |
| | mainnet key permissions (withdrawals off, IP restriction): checked on `docs/LIVE_CHECKLIST.md` |

Testnet results say **nothing about profitability**. In the dashboard they appear under the **Exchange testnet**
evidence label, separate from every performance label.

## 1. Create dedicated testnet credentials (you, outside this chat)

1. Open **https://testnet.binance.vision** and log in. At the time of writing it offers GitHub login. This creates
   a testnet-only identity, unrelated to any real Binance account.
2. Choose **Generate HMAC_SHA256 Key** (API key + secret). Give it a label such as `tradebot-testnet`.
   These keys work **only** on the testnet. Never use mainnet keys here, and never create mainnet keys for this step.
3. Copy the key and secret straight into the file in step 2 below. Don't save them anywhere else.
4. The testnet resets balances, orders and sometimes keys periodically. If the checks start failing with an
   invalid-key error, generate a new pair and repeat step 2.

## 2. Store them locally: `.env.testnet`

In the repository root (`/Users/talhaabbasi/dev/tradingbot`):

```bash
touch .env.testnet && chmod 600 .env.testnet
open -e .env.testnet          # or any editor; do NOT use `echo KEY=... >>`, which lands in shell history
```
Contents (exactly these two names):
```
BINANCE_TESTNET_API_KEY=<testnet api key>
BINANCE_TESTNET_API_SECRET=<testnet secret>
```
* `.env.testnet` is gitignored (`.env.*` rule): check with `git check-ignore -v .env.testnet`.
* It is read **only on the host** by `scripts/testnet_check.py`. It is never mounted into a container and never sent
  anywhere except the testnet.
* The checker needs the local venv: `make setup-local` (once).

## 3. Verify sandbox mode before using keys

```bash
make testnet-public
```
This uses no keys and places no orders. It builds the client in sandbox mode, **refuses** unless the spot
public/private endpoints are `testnet.binance.vision` (`assert_sandbox`), and asks the testnet for server time and
markets. Expected output: `"public": "https://testnet.binance.vision/api/v3"` and `"btc_usdt_listed": true`.
The same guard runs at the start of every keyed run; there is no code path that falls back to mainnet. If ccxt
ever changed its sandbox URLs, the checker would refuse instead of continuing.

## 4. Run the checks

```bash
make testnet-plan      # lists the 11 checks (no network)
make testnet-check     # runs them on the TESTNET; places a few tiny test orders (about 2 minutes)
```
Every check is isolated, so one failure doesn't stop the others. A cleanup step always runs: it cancels open test
orders and sells back any test BTC bought during the run. Results are always written, even after a failure.

| check | what it proves |
|---|---|
| sandbox_guard | sandbox mode on, spot endpoints on the testnet (otherwise the run refuses) |
| permissions | the account can trade spot |
| min_notional_rejected | an order below the exchange minimum is rejected cleanly |
| limit_order_lifecycle | create → fetch → cancel with our own client id |
| duplicate_client_id_rejected | a second **open** order with the same client id is rejected |
| lookup_after_ambiguous_timeout | an order can be found by client id alone (the recovery path) |
| market_buy_and_exchange_stop | a stop-loss-limit order is accepted and rests on the exchange |
| emergency_market_exit | the test position can be closed with a market order; no open orders remain |
| journal_client_id_roundtrip | the TradeMind journal assigns and records the client id; the exchange echoes it |
| journal_resolves_never_placed_order | a journaled order that never reached Binance → `not_placed` only after ≥ 3 not-found lookups over ≥ 5 min **and** absence from the real order history (V5 rule) |
| journal_cancels_orphan_open_order | order accepted but its response "lost" → found by client id and cancelled automatically |

### Expected output (success)

```
  [PASS] sandbox_guard: sandbox mode on; spot endpoints on testnet.binance.vision
  [PASS] permissions: {'canTrade': True, 'accountType': 'SPOT'}
  [PASS] min_notional_rejected: InvalidOrder
  [PASS] limit_order_lifecycle: {'status': 'open'}
  [PASS] duplicate_client_id_rejected: InvalidOrder
  [PASS] lookup_after_ambiguous_timeout: {'status': 'NEW'}
  [PASS] journal_client_id_roundtrip: {'journal_state': 'acknowledged', 'client_id_matches': True}
  [PASS] journal_resolves_never_placed_order: {'state': 'not_placed', 'events': ['not_placed']}
  [PASS] journal_cancels_orphan_open_order: {'journal_state': 'orphan_cancelled', 'exchange_status': 'CANCELED', ...}
  [PASS] market_buy_and_exchange_stop: {'filled': 0.0001, 'stop_open': True}
  [PASS] emergency_market_exit: {'open_orders_left': 0}
wrote reports/testnet/testnet_check.json  all_passed=True
```
(Exact error class names and numbers can differ.) Exit code 0 = everything passed. Any `[FAIL]` line names the check
and the reason; the run still cleans up after itself.

### Common errors

| message | meaning | fix |
|---|---|---|
| `BINANCE_TESTNET_API_KEY / BINANCE_TESTNET_API_SECRET not set` | `.env.testnet` missing, misnamed or empty | step 2; the names must match exactly |
| `REFUSING: not in Binance spot testnet sandbox mode` | safety guard: the client is not pointing at the testnet | don't work around it; tell me (it means ccxt changed its URLs) |
| `AuthenticationError` / `-2015 Invalid API-key, IP, or permissions` | wrong or expired testnet key (the testnet resets keys periodically) | generate a new key, update `.env.testnet` |
| `-1021 Timestamp for this request is outside of the recvWindow` | the Mac clock is off | System Settings → General → Date & Time → "Set automatically" |
| `InsufficientFunds` in `market_buy_and_exchange_stop` | the testnet wallet was reset to zero | wait for the periodic testnet refill or regenerate the account |
| `NetworkError` / `ExchangeNotAvailable` / timeout | testnet down or no internet | retry later; the testnet has maintenance |
| `run 'make setup-local' first` | the local Python environment is missing | `make setup-local` (once) |

## 5. Inspect the results

```bash
python3 -m json.tool reports/testnet/testnet_check.json | less
```
* `all_passed: true` **and** `completed: true` are both required. The live preflight checks this, plus every one of
  the 11 check names (`live_guard.REQUIRED_TESTNET_CHECKS`).
* `checks.<name>.ok` / `.detail`: the evidence for each check (statuses, ids, never secrets).
* `cleanup`: what was cancelled or sold back. If it shows `error`, open the testnet UI and cancel leftovers by hand.
* The file contains no keys. It can be committed as evidence after you have read it.

Troubleshooting: `-2015` / "Invalid API-key" → the keys were reset or mistyped (regenerate). `-1021` "Timestamp
outside recvWindow" → sync the host clock (System Settings → General → Date & Time → automatic). A network error
→ retry later; the testnet has occasional downtime.

## Safety properties (tests: `tests/test_exchange_reliability.py`, `tests/test_live_guard.py`)

* The checker refuses to run unless sandbox mode is on and the endpoints are the testnet; it refuses mainnet endpoints.
* It refuses without `--execute` and without keys. Keys are never printed or logged.
* The live preflight requires a completed, fully passing run that includes the journal checks.
