# Binance Spot Testnet setup (execution checks only — test funds, never real money)

**Status: PENDING.** The checker and its safety guards exist and are tested offline, but no exchange-side check
has been run yet. Running it needs testnet API keys that only you can create. Never paste keys into a chat,
an issue, a log or a commit.

## Why a testnet step exists

Freqtrade's dry-run simulates fills locally. It cannot show how the real exchange API behaves when an order is
rejected, duplicated, timed out, cancelled or partly filled, or how an exchange-side stop order is handled.
The Binance **spot testnet** (`https://testnet.binance.vision`) runs the real API with worthless test balances.

Limitations to keep in mind:
* Freqtrade 2026.11 has **no supported Binance testnet mode** (`binance: supports_demo_trading = False`). The checks
  therefore use ccxt directly in sandbox mode (`scripts/testnet_check.py`), not the Freqtrade bot. Pointing Freqtrade
  at testnet URLs through `ccxt_config` overrides is unsupported upstream and is deliberately not provided here.
* Testnet liquidity, prices and fills are **not realistic**. Testnet results say nothing about profitability or
  real slippage. They only verify API behaviour.
* The testnet periodically resets balances and orders.
* Withdrawal permissions cannot be read on the testnet. The mainnet key checks (trade-only, withdrawals disabled,
  IP restriction) remain on `docs/LIVE_CHECKLIST.md`.

## One-time setup (you, outside this chat)

1. Open https://testnet.binance.vision and sign in with GitHub. This creates a **testnet-only** account, separate
   from any real Binance account.
2. Generate an HMAC API key there (testnet keys only work on the testnet).
3. On this machine, create `.env.testnet` in the repository root. It is gitignored by the `.env.*` rule:
   ```
   BINANCE_TESTNET_API_KEY=<your testnet key>
   BINANCE_TESTNET_API_SECRET=<your testnet secret>
   ```
   Then run `chmod 600 .env.testnet`. Use testnet keys only. **Never** put mainnet keys in this file.
4. If it is not set up yet, create the local venv: `make setup-local`. The checker runs on the host, so the key file is
   never mounted into any container.

## Run

```
make testnet-plan      # lists the checks (no network)
make testnet-check     # runs them on the TESTNET; places a few tiny test orders, then cancels or closes them
```

Results are written to `reports/testnet/testnet_check.json` (no secrets). Checks:

| check | what it proves |
|---|---|
| sandbox_guard | the client is in sandbox mode and the spot endpoints are `testnet.binance.vision` (otherwise it refuses to run) |
| permissions | the account can trade spot |
| min_notional_rejected | orders below the exchange minimum are rejected cleanly |
| limit_order_lifecycle | create → fetch → cancel, using our own clientOrderId |
| duplicate_client_id_rejected | the exchange rejects a second open order with the same clientOrderId |
| lookup_after_ambiguous_timeout | an order can be found by clientOrderId alone, which is the recovery path after a timeout |
| market_buy_and_exchange_stop | a stop-loss-limit order is accepted and rests on the exchange |
| emergency_market_exit | the test position can be closed with a market order, leaving no open orders |

## Safety properties (tested in `tests/test_exchange_reliability.py`)

* The checker refuses to run unless sandbox mode is on and the endpoints are the testnet. It refuses mainnet endpoints.
* It refuses to run without `--execute`, and it refuses when the keys are missing.
* Keys come only from environment variables or `.env.testnet`. They are never printed, logged or written to the
  results file.
* Client order ids are at most 36 characters (the Binance limit).

## What remains after the testnet passes

The testnet result is one of the 20 live requirements (see `reports/LIVE_READINESS_REPORT.md`). It does not
make the system eligible for real money. Profitability validation, the locked holdout and prospective paper
evidence are separate, unmet requirements.
