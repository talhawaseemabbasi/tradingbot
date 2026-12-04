# Architecture

```
                 ┌────────────────────── Docker Compose project "tradebot" (all ports 127.0.0.1) ──────────────────────┐
 Binance public  │  tradebot (Freqtrade dry-run)            tradebot-ai-shadow            tradebot-scheduler             │
 OHLCV / order   │  ├ TradeMindV2Strategy                    ├ TradeMindStrategy (FreqAI)   ├ heartbeat watchdog           │
 book (CCXT) ───►│  │  ├ v2_frames: research features,       │  LightGBM 24h retrain,       ├ hourly data sync + manifest  │
                 │  │  │  regimes, family signals (causal)   │  promotion gate, registry    ├ degradation monitor (suspend)│
                 │  │  ├ decision engine BUY/SELL/HOLD/      │  shadow_only: never trades   ├ daily/weekly/monthly summary │
                 │  │  │  SUSPEND (+ audit, shadow logging)  └──────────────────────────────├ paper evidence report        │
                 │  │  └ approved-strategy registry (empty => HOLD)                         └ daily SQLite backups         │
                 │  ├ TradeMindBaseStrategy: custom_stake_amount + confirm_trade_entry → RiskEngine (fail closed)    │
                 │  └ exits: per-trade stop (exchange stop-limit), gap exit, take-profit, time limit, signal          │
                 │        │ risk_state.sqlite (intents, decisions, events, signals, equity, halts, heartbeat)       │
                 │        ▼                                                                                          │
                 │  tradebot-api (FastAPI, read-only, bearer token, rate limited) ──► React dashboard (8 pages)     │
                 │  tradebot-live (profile "live", restart "no", needs single-use activation) — NOT running         │
                 └────────────────────────────────────────────────────────────────────────────────────────────────┘
 Offline research: scripts/research_v2.py → backend/trademind/research/* → reports/research_v2/*, reports/*.md
```

## Components

| Path | Role |
|---|---|
| `backend/trademind/risk/` | Independent risk engine: sizing, limits, halts, intents (duplicate-order guard), reconciliation, kill switch, persisted state |
| `backend/trademind/ft/base_strategy.py` | Wires the risk engine into Freqtrade's real entry path. Every callback fails closed. |
| `backend/trademind/ft/v2_frames.py` + `user_data/strategies/TradeMindV2Strategy.py` | Production decision engine on Freqtrade, using the same signal code as research |
| `backend/trademind/decision.py` | BUY/SELL/HOLD/SUSPEND logic and approved-strategy registry validation |
| `backend/trademind/research/` | V2 research engine: features, regimes, strategy families, conservative simulator, walk-forward, ML, statistics |
| `backend/trademind/ft/freqai_model.py` | FreqAI champion/challenger model (purged evaluation, rollback, out-of-distribution rejection, registry) |
| `backend/trademind/scheduler.py`, `backup.py` | Automation, watchdog, summaries, backups |
| `backend/trademind/live_guard.py` | Live activation preflight and single-use activation |
| `backend/trademind/api/` | Read-only monitoring API (V1 + V2 endpoints) |
| `frontend/` | React/TypeScript/Tailwind dashboard (read-only) |

## Data flow and causality
1. Freqtrade/CCXT downloads closed candles (`scripts/data.py`). Quality checks write `reports/data_manifest.json`.
2. Indicators and features are computed on closed candles only. Higher-timeframe and BTC context are merged with
   `causal_merge`, which exposes a candle only after it has closed (tested).
3. Signals fire on a candle's close. Entries execute no earlier than the next candle's open.
4. The risk engine sizes the trade, records a deterministic intent, and confirms it immediately before the order is placed.
5. Exits: an exchange-side stop-limit, a market exit if price is already through the stop, take-profit, time limit, and the strategy's exit signal.

## Single execution authority
Only Freqtrade places orders. The API, dashboard, scheduler and Telegram notifier are read-only or send-only.
