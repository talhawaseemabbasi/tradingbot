# Live trading (locked)

Live trading is implemented, but locked. It needs **all 20** requirements in `reports/VALIDATION_GATE.json`
to be PASS, plus an owner-run interactive activation. At the time of writing the system is **not eligible**
(see `reports/LIVE_READINESS_REPORT.md`).

## The 20 requirements (checked by `make live-check`)
1 passing research validation · 2 positive OOS net returns · 3 statistically credible expectancy · 4 profit factor ·
5 drawdown · 6 stress tests · 7 no unresolved leakage · 8 no critical defects · 9 prospective paper validation ·
10 exchange reconciliation testing · 11 security controls · 12 exchange authorization and account eligibility ·
13 Pakistan compliance (PVARA licence status verified from the regulator, not an NOC) · 14 independent review
(`reports/INDEPENDENT_REVIEW.json`) · 15 explicit owner authorization (typed phrase) · 16 capital limit ·
17 verified API permissions · 18 withdrawals disabled · 19 working kill switch · 20 secure production config.

## Procedure (future, owner only)
1. Complete `docs/LIVE_CHECKLIST.md`.
2. Create `config.live.json` (from `config.live.example.json`), `config/risk.live.json` (with `mode: live`,
   `live_max_capital`, `live_max_loss_tolerance`), `config/compliance.json` and `.env.live` (keys).
3. `make live-check`: every failure is listed. Secrets are never printed.
4. `make live`: preflight → typed confirmation on a TTY → single-use activation (expires in 15 min), bound to the
   code, config, risk limits, strategy registry and gate fingerprints → starts `tradebot-live`.
5. The bot verifies and consumes the activation at startup. If anything changed, entries stay blocked.

## Pilot rules
Small owner-chosen capital. No automatic capital increases, no risk increase after losses, no borrowing, no
transfers, no withdrawals. Any capital or limit change needs a new review and activation. If live results breach
approved limits, the risk engine halts new entries for investigation.

## Exchange integration (via Freqtrade/CCXT)
Balance and available-balance retrieval, market and limit orders, order-status tracking, partial fills, cancellation,
exchange stop-limit orders (`stoploss_on_exchange`), trade history, fee retrieval, rate limiting and retries are
Freqtrade/CCXT features in use. TradeMind adds: deterministic entry intents (duplicate guard), reconciliation of
exchange open orders and balances before any entry, a critical halt on unknown orders or positions, and
"unknown ≠ not placed" handling (unresolved intents block entries until a human resolves them).
Limitation: Freqtrade 2026.11 does not let strategies set exchange `clientOrderId`s. Duplicate protection therefore relies on
intents, one-position-per-pair and reconciliation.

## Testnet
Binance spot testnet works through CCXT sandbox mode (`"ccxt_config": {"sandbox": true}` plus testnet keys). It has not
been run: it needs testnet credentials the owner must create. Test-net fills do not reflect real liquidity.
