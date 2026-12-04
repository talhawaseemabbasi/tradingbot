# TradeMind AI

An autonomous crypto **spot, long-only** trading research system built on Freqtrade + FreqAI (LightGBM).
It ships **paper-only**. Live trading is possible only through an explicit, local, multi-step gate that
fails closed.

> **Read this first.** Profitability is an unproven hypothesis. Backtests and paper results do not
> establish that this system makes money. It can lose money in live trading, including more than the
> configured limits (stops can gap or fail). Nothing here is financial advice. See
> [Research status](#research-status--actual-evidence) for what has actually been measured.

---

## Contents
1. [Research status / actual evidence](#research-status--actual-evidence)
2. [Quick start](#quick-start)
3. [Commands](#commands)
4. [How it works](#how-it-works)
5. [Quant concepts for full-stack developers](#quant-concepts-for-full-stack-developers)
6. [Risk controls](#risk-controls)
7. [Model lifecycle](#model-lifecycle)
8. [Research and validation](#research-and-validation)
9. [Paper trading and monitoring](#paper-trading-and-monitoring)
10. [Live trading (gated)](#live-trading-gated) and [security](#security)
11. [Repository layout](#repository-layout)
12. [Tests](#tests)
13. [Known limitations](#known-limitations)
14. [Versions and platform](#versions-and-platform)

---

## Research status / actual evidence

<!-- RESULTS:START -->
_Filled in from `reports/research_report.md` after `make backtest && make analysis && make report`._
<!-- RESULTS:END -->

---

## Quick start

Paper trading needs **no exchange account and no API keys**. It uses public market data and simulated fills.

### macOS / Linux (Docker, recommended)
Requires Docker Desktop (macOS) or Docker Engine + Compose v2 (Linux), with about 8 GB of RAM available to Docker.
```bash
git clone <this repo> && cd tradingbot
make setup          # creates .env with random LOCAL credentials, builds the `tradebot` image
make data           # downloads public BTC/ETH OHLCV since 2021-08 and verifies it
make test           # 150+ tests, no network, no trading
make paper          # starts container `tradebot` (dry-run) + `tradebot-api` (read-only dashboard)
make status         # risk / kill switch / heartbeat
```
Dashboard: build it once with `make frontend` (needs Node 18+), then open http://127.0.0.1:8090 and paste
`TRADEMIND_API_TOKEN` from `.env`. On first start the bot downloads data and trains its first models,
which takes a few minutes. Until a model passes the promotion gate, it makes **no entries** (by design).

On Linux, if the container can't write to `user_data/`, run `sudo chown -R 1000:1000 user_data reports`
(the image runs as uid 1000).

### Windows
Use Docker Desktop with the **WSL2** backend and run everything inside a WSL2 Ubuntu shell
(`git`, `make` and `python3` available there). The commands are the same as above. Native Windows Python
is not tested. TA-Lib and file locking (`fcntl`) assume a POSIX environment.

### Native Python (no Docker; macOS/Linux)
Requires Python ≥ 3.12. Tested with 3.12.16 on macOS arm64.
```bash
make setup-local                                   # .venv from requirements.lock
make RUNTIME=local data test backtest report
make paper-local                                   # foreground dry-run bot
```

---

## Commands

| Command | What it does |
|---|---|
| `make setup` | Create `.env` (random local API credentials), state dirs, build the image |
| `make data` | Download public OHLCV via Freqtrade/CCXT, run quality checks, write `reports/data_manifest.json` |
| `make test` | Full test suite (no network). Writes `reports/test_summary.json` |
| `make lint` | ruff + `docker compose config` validation |
| `make backtest` | Development-period research: model vs cash/buy-and-hold/random/EMA + stress tests |
| `make analysis` | Freqtrade `lookahead-analysis` + `recursive-analysis` |
| `make report` / `make validate` | Metrics, regimes, bootstrap CIs, **gate report** |
| `make holdout` | Evaluate the locked holdout **once** (logged; only after the design is frozen) |
| `make paper` | Start paper trading (`tradebot`) + read-only API/dashboard (`tradebot-api`) |
| `make status` / `make logs` | Risk status / follow logs |
| `make kill` | **Engage the persistent kill switch** (blocks entries; stops and exits stay managed) |
| `make emergency-stop` | Kill switch, then stop the bot process (does **not** liquidate) |
| `make unkill` / `make risk-reset KIND=…` | Interactive, human-reviewed resets |
| `make stop` | Graceful stop of the paper services |
| `make paper-report` | Paper evidence (continuous days, outages, incidents) |
| `make live-preflight` / `make live` | **Gated** live activation. See [Live trading](#live-trading-gated) |

`RUNTIME=docker` is the default. All one-off jobs run in short-lived containers from the `tradebot` image.

---

## How it works

```
 public OHLCV (Binance via CCXT) ──► data quality + manifest
            │
            ▼
 Freqtrade (single execution authority, dry-run by default)
   ├─ TradeMindStrategy ── FreqAI ── TradeMindLGBMRegressor
   │     features: causal 15m/1h/4h (returns, RSI, EMA20/50/200, MACD, ATR, Bollinger, volume, volatility)
   │     target:   log(close[t+4] / open[t+1])   (from the next executable price)
   │     candidate gate: purged 7-day eval vs naive + incumbent → promote or keep incumbent
   │     OOD check: too many features outside training range → prediction invalid
   │
   ├─ entry signal:  valid fresh prediction > round-trip costs + margin, trend + volatility filters
   ├─ custom_stake_amount ─► RiskEngine.evaluate_entry  (sizes; records an approval intent)
   ├─ confirm_trade_entry ─► RiskEngine.confirm_entry   (requires that approval; fail-closed)
   ├─ order (market) ─► stop on exchange (stop-limit) + TradeMind exits
   └─ exits: stop · take-profit (1.5R) · time limit (8 candles) · signal invalidated · gap-through-stop
            │
            ▼
 risk_state.sqlite (intents, audit log, signals, events, equity) ─► read-only API ─► React dashboard
                                                                 └► send-only Telegram notifier
```

**Every entry path goes through the gate.** Freqtrade calls `custom_stake_amount` and
`confirm_trade_entry` for strategy signals **and** force-entries (REST API, FreqUI, Telegram). This was
verified in the Freqtrade 2026.11 source. Freqtrade wraps both callbacks with *fail-open* defaults (an
exception means "allow"), so TradeMind catches every exception itself and returns "reject". An entry
needs an approval tied to a real strategy signal on the latest closed candle, so a force entry without a
signal is refused. Force entry is also disabled in the config.

---

## Quant concepts for full-stack developers

* **Candle (OHLCV):** open/high/low/close/volume for a fixed interval (15m here). A candle's values are
  only final when it **closes**. Using an unfinished candle is a classic bug.
* **Lookahead bias:** using information that wasn't available at decision time (e.g. today's close to
  trade at today's open). It makes backtests look great and live trading fail. We prevent it with causal
  features (tests perturb the future and check the past doesn't change), labels that start at the next
  candle's open, higher-timeframe merges that wait for candle close, and Freqtrade's `lookahead-analysis`.
* **Walk-forward evaluation:** retrain on a rolling 90-day window, predict the next 7 days, slide
  forward. Every prediction is genuinely out-of-sample for the model that made it.
* **Purging:** a label that spans 4 future candles overlaps the next window. Those rows are removed from
  training so the evaluation window is truly unseen.
* **Costs matter more than you think:** 0.15% per side (fee + spread + slippage) is 0.30% per round trip.
  A model must predict moves bigger than that, which is why the entry threshold is costs + margin.
* **Win rate is misleading.** A 90% win rate can lose money if the losses are large. Look at
  **expectancy** (average net profit per trade), **profit factor** (gross wins ÷ gross losses),
  **maximum drawdown** (worst peak-to-trough fall) and risk-adjusted return (**Sharpe/Sortino**).
* **Overfitting:** tuning until the backtest looks good fits noise. That's why the thresholds are
  preregistered, the holdout is locked, and the system is compared with random entries.
* **HOLD is normal.** Most of the time the right action is to do nothing.

---

## Risk controls

Paper values are illustrative research limits (`config/risk.example.json`), **not guaranteed maximum losses**.

| Control | Default (paper) | Where enforced |
|---|---|---|
| Risk per trade | 0.5% of equity at the stop, incl. costs | `risk/sizing.py` |
| Aggregate open risk | ≤ 1% of equity (BTC and ETH treated as one correlated group) | `risk/engine.py` |
| Position size | risk ÷ (stop distance + round-trip costs), capped by cash (1% fee reserve), 50% per trade, 100% total, lot step rounded **down**; below exchange minimum → **skip** | `risk/sizing.py` |
| Max simultaneous trades | 2 (one per pair) | engine + Freqtrade |
| Daily loss limit | 2% (UTC day, realized + unrealized, net of fees) → halt until next UTC day | engine |
| Peak drawdown | 10% from the persisted high-water mark → **critical halt, human reset** | engine |
| Loss streak | 3 consecutive losses → 24h cooldown | engine (derived from the trade DB) |
| Stale data / model / API | candle > 10 min late, model > 72h old or invalid, orderbook failure or spread > 0.2% → no entry | engine |
| Unknown order state / unreconciled start | blocks all entries until reconciled | engine + strategy |
| Kill switch | persistent file. Blocks entries, cancels pending entries, keeps exits | `risk/killswitch.py` |
| Stops | per-trade ATR stop (0.4–3%), 3% hard backstop, exchange-native stop-limit, gap exit at open | strategy |
| Freqtrade protections | Cooldown, StoplossGuard, MaxDrawdown (defence in depth) | strategy |

Live trading additionally needs an operator-set `live_max_capital` and `live_max_loss_tolerance`. Limits
are never changed automatically.

---

## Model lifecycle

* **Retrain cadence:** every 24h live (`live_retrain_hours`), on a rolling 90-day window. Backtests retrain weekly.
* **Candidate gate (every retrain):** fit on ~83 days. Evaluate on the most recent 7 days (purged, never
  used for fitting or early stopping) against (a) a zero-return naive baseline and (b) the **incumbent
  model on the same 7 days**. Rules: finite and non-degenerate predictions, Spearman IC ≥ 0, MAE no more than
  5% worse than naive, signals not losing on the window, and not worse than the incumbent beyond a tolerance.
* **Rollback:** a rejected candidate raises inside FreqAI's training loop, so FreqAI keeps serving the
  incumbent. Retries back off for 6h. If the incumbent ages past 72h, predictions are invalid and entries stop.
* **Out-of-distribution:** if more than 15% of a row's features fall outside the training range's 0.5–99.5%
  quantiles, the prediction is invalid.
* **Versioning:** every candidate (promoted or rejected) is appended to
  `user_data/models/<identifier>/trademind_registry.jsonl` with its data range, row counts, purged rows,
  feature and data hashes, hyperparameters, library versions, metrics and decision.
* The model can never change risk limits or strategy parameters.

---

## Research and validation

Protocol and preregistered gates: [docs/RESEARCH_PROTOCOL.md](docs/RESEARCH_PROTOCOL.md).
```bash
make data && make backtest && make analysis && make test && make report   # development period
make holdout     # only once, after the design is frozen
make report      # gates now include the holdout
```
Outputs: `reports/research_report.md` (human-readable), `reports/research_metrics.json`,
`reports/gate_report.json` (used by the live preflight), and raw exports in `reports/runs/` (gitignored).
If the gate result is FAIL or INCONCLUSIVE, the system stays paper-only. Do not tune parameters to pass gates.

---

## Paper trading and monitoring

`make paper` runs container **`tradebot`** (Freqtrade dry-run, `$100` simulated wallet) and
**`tradebot-api`** (read-only, token-authenticated, localhost-only monitoring API that also serves the dashboard).

* Dashboard panels: PAPER/LIVE mode banner, equity, net/realized/unrealized P&L, fees, drawdown,
  trades, signals with timestamps, model age and promotion history, health/heartbeat, risk status, the
  audit log of every risk decision, alerts and logs. Unavailable data shows as "—", never as a made-up number.
* Optional send-only Telegram: set `TRADEMIND_TELEGRAM_BOT_TOKEN` and `TRADEMIND_TELEGRAM_CHAT_ID` in
  `.env` to get fills, risk trips, model events and daily summaries. Secrets are redacted.
* Run at least 60–90 days continuously, then `make paper-report`. Paper fills are simulated against the
  live order book and still differ from real fills.
* Check `make status` at least daily. Automation doesn't replace human review.

---

## Live trading (gated)

Live mode **cannot** start by default:
1. There is no `config.live.json`. Only a non-secret template exists, and Compose refuses to mount a missing file.
2. `make live` runs a preflight that requires: a PASS gate report for the same strategy fingerprint,
   ≥ 60 days of paper evidence, a verified compliance record, a live risk config with a capital cap and
   loss tolerance, credentials in the environment (never printed), and no kill switch or unresolved halts.
3. An **interactive TTY confirmation** (typed phrase; refused in CI and non-interactive sessions).
4. A **single-use activation record** that expires in 15 minutes. The strategy verifies and consumes it
   at startup and blocks all entries otherwise, even if someone runs `freqtrade trade` directly.
5. The live container never restarts automatically. Every restart needs a new activation.

Work through [docs/LIVE_CHECKLIST.md](docs/LIVE_CHECKLIST.md) (including the PVARA/licensing items)
before considering a small pilot. The emergency procedures are in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Security

* Secrets live only in `.env` / `.env.live` (gitignored, mode 600) or a secret manager. Configs hold no keys.
* All ports bind to `127.0.0.1`. Use an SSH tunnel or VPN for remote access, and never publish 8080/8081/8090.
* API keys: trade-only, withdrawals disabled, IP-restricted, dedicated subaccount.
* Logs, notifications and API responses pass through redaction.
* The monitoring API has no write endpoints. Live activation, the kill switch and resets are local CLI only.

---

## Repository layout
```
backend/trademind/        risk engine, sizing, state, kill switch, data quality, features, validation,
                          model registry/promotion, live guard, API, notifier, Freqtrade adapters (ft/)
user_data/strategies/     TradeMindStrategy (FreqAI), EmaBaseline, RandomBaseline, BuyAndHold
user_data/freqaimodels/   TradeMindLGBMRegressor, TradeMindRFRegressor
config.paper.json         paper config (dry-run)      config.live.example.json  non-secret live template
config/                   risk.example.json, research.json (preregistered), compliance.example.json, overrides/
scripts/                  setup, data, research, report, tm (operator CLI), test_summary
tests/                    unit, integration, end-to-end (fixtures, no network)
frontend/                 React + TypeScript + Tailwind read-only dashboard
reports/                  measured outputs (manifest, research report, gates); raw runs in reports/runs/
docs/                     PLAN, RESEARCH_PROTOCOL, RUNBOOK, LIVE_CHECKLIST, API_CONTRACT
```

## Tests
`make test` (Docker) or `make RUNTIME=local test`. The tests block all socket connections, so they cannot
reach an exchange. Coverage includes causal features and label alignment, HTF merge causality, split
purging, sizing/rounding/minimum notional, fees, aggregate and correlated risk, daily reset, drawdown,
cooldown, stale data and model, API outage, unknown and pending orders, duplicate prevention, restart
reconciliation, protective exits, kill switch, force-entry rejection, live-gate failure modes, API auth,
secret redaction, and an end-to-end FreqAI backtest on synthetic fixtures (data → prediction → gated
decision → order → exit → metrics).

## Known limitations
See the final section of `reports/research_report.md` and the list below:
* Backtests model spread and slippage as a fixed per-side cost. Intra-candle order of events is unknown,
  so we use conservative rules, but real fills can be worse, especially in fast markets.
* In backtests a rejected model candidate produces no trades for that week. Live keeps the incumbent
  (up to 72h), so live trade frequency can differ.
* Paper trading simulates fills. Stop-limit orders can fail to fill during gaps.
* The research data source (Binance) may differ from the exchange you are licensed to use. Re-validate on that venue's data.
* A sleeping laptop stops the bot. For live, use an always-on host (paid infrastructure).

## Versions and platform
Freqtrade **2026.11** (Docker `freqtradeorg/freqtrade:2026.11_freqai@sha256:3faf7ae7…`, Python 3.14.10,
LightGBM 4.7.0, pandas 3.1.1, numpy 2.5.5, scikit-learn 1.9.1, ccxt 4.5.94). Local venv: Python 3.12.16
(`requirements.lock`). Developed and tested on macOS 27 arm64 with Docker 29.9 / Compose v5.6 (8 CPU, 8 GB
VM). Dashboard: React 18.3.1, Vite 5.4.21, TypeScript 5.6.3, Tailwind 3.4.19.
