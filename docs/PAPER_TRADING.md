# Paper trading

## What runs
`make paper` starts four containers in the `tradebot` Compose project:

| Container | Purpose |
|---|---|
| `tradebot` | Freqtrade **dry-run** with `TradeMindV2Strategy`: the decision engine, risk engine, simulated orders against the live order book, 100 USDT virtual wallet (`dry_run_wallet`). |
| `tradebot-ai-shadow` | FreqAI LightGBM retrains every 24h with the champion/challenger gate on live data. `shadow_only`: **never opens positions**. |
| `tradebot-scheduler` | Watchdog, hourly data sync, degradation monitor, daily/weekly/monthly summaries, daily backups. |
| `tradebot-api` | Read-only monitoring API + dashboard on http://127.0.0.1:8090. |

## What it trades
Only strategies listed with `"mode": "paper"` in `config/approved_strategies.json` **and** marked passing in the
current research gate report **and** approved by the owner. Otherwise every decision is HOLD ("no validated
strategy: remain in cash"). Shadow strategies (`"mode": "shadow"`) are evaluated and logged every candle without
trading. That is prospective evidence, not profitability evidence.

## Approving a strategy for paper trading (owner action)
1. The strategy must be `DEV_PASS` (or holdout `PASS`) in `reports/research_v2/gates.json`.
2. Add an entry with `id`, `family`, `tf`, `params` (exactly the research config), `"mode": "paper"`,
   `research_candidate`, `gates_sha256` (`shasum -a 256 reports/research_v2/gates.json`), `approved_by` and `approved_at`.
3. Restart `tradebot`. If the gate report changes, the approval becomes stale and is ignored.

## The prospective trial
* At least 90 days, extended if there are too few closed trades. Record the initial virtual balance (100 USDT).
* Everything is recorded: signals and decisions (`signals` and `decisions` tables), accepted and rejected entries with
  reasons, simulated fills and exits (Freqtrade DB), fees, risk events, outages (heartbeat gaps in
  `make paper-report`), strategy changes (registry in git) and model changes (FreqAI registry).
* Do not backdate, reset a losing paper account, or hide downtime. A material strategy change restarts the trial.
* `make paper-report` writes `reports/paper_evidence.json`. Paper fills are simulated and can be better than real fills.

## Daily routine
`make status` → check halts, heartbeat and decisions. `make logs` for detail. The dashboard shows the same data,
labelled PAPER.
